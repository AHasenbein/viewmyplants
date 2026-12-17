"""Movement detection and email alerts for the plant cam.

Every movement is written to the log. Emails are sent only when email.json exists (make it with
set_email.py). To pause them, create a file called alerts_off in this folder: empty means off until it is
deleted, a time like 2026-12-19T03:00 means off until then. A file called one_test lets a single alert
through while they are paused."""
import json, logging, os, queue, smtplib, threading, time
from datetime import datetime
from email.message import EmailMessage
import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(HERE, "email.json")
OFF = os.path.join(HERE, "alerts_off")
ONE_TEST = os.path.join(HERE, "one_test")
PAGE = "https://ahasenbein.github.io/viewmyplants/"
PIXEL_DIFF = 22         # how much a pixel must change (0-255)
MIN_AREA = 0.02         # biggest changed patch, as a share of the picture: swaying leaves are smaller, a person is bigger
LIGHTS_AREA = 0.65      # more than this changing at once is usually a light switch: start over with the new picture
NEED, WINDOW = 3, 5     # movement in 3 of the last 5 pictures (about a second)
COOLDOWN = 600          # seconds between emails
MAX_PER_DAY = 30
log = logging.getLogger("plantcam")


class Detector:
    def __init__(self):
        self.bg = None
        self.hits = []
        self.area = 0.0

    def update(self, frame):
        """Feed one camera picture; returns True while something is moving."""
        g = cv2.cvtColor(cv2.resize(frame, (320, 180), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
        g = cv2.GaussianBlur(g, (9, 9), 0).astype(np.float32)
        if self.bg is None:
            self.bg = g
            return False
        gain = float(np.median((g + 1) / (self.bg + 1)))
        d = g - self.bg * gain                  # ignore the whole picture getting brighter or darker
        d -= np.median(d)
        mask = (np.abs(d) > PIXEL_DIFF).astype(np.uint8)
        if mask.mean() > LIGHTS_AREA or not 0.75 < gain < 1.33:
            # One jump is a light. Several in a row is something big right in front of the camera.
            self.bg, self.area = g, 1.0
            self.hits = (self.hits + [True])[-WINDOW:]
            return sum(self.hits) >= NEED
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        n, _, stats, _ = cv2.connectedComponentsWithStats(mask)
        self.area = stats[1:, cv2.CC_STAT_AREA].max() / mask.size if n > 1 else 0.0
        cv2.accumulateWeighted(g, self.bg, 0.03)  # things that stay put become background in several seconds
        self.hits = (self.hits + [self.area > MIN_AREA])[-WINDOW:]
        return sum(self.hits) >= NEED


def paused():
    try:
        with open(OFF, encoding="utf-8") as f:
            until = f.read().strip()
    except FileNotFoundError:
        return False
    try:
        return datetime.now() < datetime.fromisoformat(until)
    except ValueError:
        return True


def send(cfg, when, photos):
    m = EmailMessage()
    m["Subject"] = f"Plant cam: movement at {when:%I:%M %p}".replace(" 0", " ")
    m["From"], m["To"] = cfg["user"], cfg["to"]
    m.set_content(f"Something moved in front of the plant cam at {when:%I:%M %p on %A, %B %d}.\n\nWatch live: {PAGE}\n")
    for i, p in enumerate(photos, 1):
        m.add_attachment(p, maintype="image", subtype="jpeg", filename=f"movement-{when:%Y%m%d-%H%M%S}-{i}.jpg")
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as s:
        s.login(cfg["user"], cfg["password"])
        s.send_message(m)


class Alerts:
    """Call picture() with every frame. Detection never waits for email."""
    def __init__(self):
        self.det = Detector()
        self.ready_at = time.monotonic() + 20   # let the camera's exposure settle first
        self.moving_until = 0.0
        self.last_mail = -COOLDOWN
        self.day, self.sent_today = None, 0
        self.event = None                       # (time, start, photos) being collected
        self.outbox = queue.Queue(maxsize=20)
        threading.Thread(target=self.mailer, daemon=True).start()

    def picture(self, frame, jpg):
        now = time.monotonic()
        moving = self.det.update(frame)
        if now < self.ready_at:
            return
        if moving:
            if now > self.moving_until:
                log.info("movement, %.1f%% of the picture", self.det.area * 100)
                self.maybe_start(now, jpg)
            self.moving_until = now + 30        # one log line per visit, not per frame
        if self.event:
            when, start, photos = self.event
            if now - start >= 2 * len(photos):  # three photos, 2 seconds apart
                photos.append(jpg)
            if len(photos) >= 3:
                self.event = None
                try:
                    self.outbox.put_nowait((when, photos))
                except queue.Full:
                    log.info("email queue full, alert dropped")

    def maybe_start(self, now, jpg):
        today = datetime.now().date()
        if today != self.day:
            self.day, self.sent_today = today, 0
        if not os.path.exists(CONFIG):
            return
        if os.path.exists(ONE_TEST):
            os.remove(ONE_TEST)
            log.info("sending the one test alert")
        elif paused():
            return
        elif now - self.last_mail < COOLDOWN or self.sent_today >= MAX_PER_DAY:
            return
        self.last_mail, self.sent_today = now, self.sent_today + 1
        self.event = (datetime.now(), now, [jpg])

    def mailer(self):
        while True:
            when, photos = self.outbox.get()
            for attempt in range(60):           # keeps trying for about an hour if the internet is down
                try:
                    with open(CONFIG, encoding="utf-8") as f:
                        send(json.load(f), when, photos)
                    log.info("alert email sent")
                    break
                except Exception as e:
                    if attempt in (0, 59):
                        log.info("alert email failed (try %d): %s", attempt + 1, type(e).__name__)
                    time.sleep(60)
