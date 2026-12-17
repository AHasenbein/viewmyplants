"""Plant cam: keeps the webcam open and serves the newest frame at http://127.0.0.1:8090/frame.jpg
Tailscale Funnel publishes that port; the page at ahasenbein.github.io/viewmyplants polls it.
Run by the scheduled task "PlantCam". Log: plantcam.log next to this file."""
import ctypes, logging, os, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from logging.handlers import RotatingFileHandler
import cv2
import motion

HOST, PORT = "127.0.0.1", 8090
CROP = None                     # None = whole camera view, or (x1, y1, x2, y2) within the 1280x720 picture
OUT_WIDTH = 1280                # the camera's maximum is 1280x720
FPS = 5
QUALITY = 75
STALE = 10                      # seconds without a new frame before we report the camera as offline
MAX_BYTES_PER_SEC = 3_000_000   # total upload cap across all viewers (about 24 Mbit/s)
ORIGIN = "https://ahasenbein.github.io"

here = os.path.dirname(os.path.abspath(__file__))
log = logging.getLogger("plantcam")
log.setLevel(logging.INFO)
_h = RotatingFileHandler(os.path.join(here, "plantcam.log"), maxBytes=500_000, backupCount=1)
_h.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
log.addHandler(_h)

latest = (None, 0.0)            # (jpeg bytes, monotonic capture time)
budget_lock = threading.Lock()
budget, budget_at = float(MAX_BYTES_PER_SEC), time.monotonic()


def grab():
    global latest
    alerts = motion.Alerts()
    while True:
        cap = None
        try:
            cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
            log.info("camera open=%s", cap.isOpened())
            fails, due = 0, 0.0
            while fails < 30:
                ok, f = cap.read()
                if not ok:
                    fails += 1
                    time.sleep(0.1)
                    continue
                fails = 0
                now = time.monotonic()
                if now < due:
                    continue
                due = now + 1 / FPS
                if CROP and f.shape[:2] == (720, 1280):
                    x1, y1, x2, y2 = CROP
                    f = f[y1:y2, x1:x2]
                elif CROP:
                    # Unexpected size: never publish more of the room than the crop allows.
                    raise RuntimeError(f"unexpected frame size {f.shape}")
                view = f
                h, w = f.shape[:2]
                if w != OUT_WIDTH:
                    f = cv2.resize(f, (OUT_WIDTH, round(h * OUT_WIDTH / w)), interpolation=cv2.INTER_AREA)
                ok, j = cv2.imencode(".jpg", f, [cv2.IMWRITE_JPEG_QUALITY, QUALITY])
                if ok:
                    latest = (j.tobytes(), now)
                    try:
                        alerts.picture(view, latest[0])
                    except Exception as e:      # a detector problem must never stop the stream
                        log.info("motion error: %s", e)
            log.info("camera stopped giving frames, reopening")
        except Exception as e:
            log.info("camera error: %s", e)
        finally:
            if cap is not None:
                cap.release()
        time.sleep(5)


def spend(n):
    global budget, budget_at
    with budget_lock:
        now = time.monotonic()
        budget = min(MAX_BYTES_PER_SEC, budget + (now - budget_at) * MAX_BYTES_PER_SEC)
        budget_at = now
        if budget < n:
            return False
        budget -= n
        return True


class PowerStatus(ctypes.Structure):
    _fields_ = [("ac", ctypes.c_ubyte), ("flag", ctypes.c_ubyte), ("percent", ctypes.c_ubyte),
                ("saver", ctypes.c_ubyte), ("left", ctypes.c_ulong), ("full", ctypes.c_ulong)]


def battery():
    """'93 charging', '93 plugged' or '93 battery'; '' if Windows doesn't know."""
    s = PowerStatus()
    if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(s)) or s.percent > 100 or s.ac > 1:
        return ""
    return f"{s.percent} " + ("battery" if s.ac == 0 else "charging" if s.flag & 8 else "plugged")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 15

    def log_message(self, *a):
        pass

    def reply(self, code, body=b"", ctype="text/plain"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", ORIGIN)
        self.send_header("Access-Control-Expose-Headers", "X-Battery")
        self.send_header("X-Battery", battery())
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.split("?", 1)[0] != "/frame.jpg":
            return self.reply(404, b"not found")
        jpg, at = latest
        if jpg is None or time.monotonic() - at > STALE:
            return self.reply(503, b"camera offline")
        if not spend(len(jpg)):
            return self.reply(429, b"busy")
        self.reply(200, jpg, "image/jpeg")


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False     # on Windows, reuse would let a second copy bind the same port
    slots = threading.BoundedSemaphore(100)

    def process_request(self, request, addr):
        if not self.slots.acquire(blocking=False):
            return self.shutdown_request(request)
        super().process_request(request, addr)

    def process_request_thread(self, request, addr):
        try:
            super().process_request_thread(request, addr)
        finally:
            self.slots.release()

    def handle_error(self, request, addr):
        pass


if __name__ == "__main__":
    server = Server((HOST, PORT), Handler)      # fails here if another copy is already running
    threading.Thread(target=grab, daemon=True).start()
    # ES_CONTINUOUS | ES_SYSTEM_REQUIRED: no idle sleep while this runs (the screen may still turn off)
    ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)
    log.info("serving on %s:%s", HOST, PORT)
    server.serve_forever()
