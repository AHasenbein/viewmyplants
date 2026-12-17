"""Run once by hand: asks for the Gmail address and app password, checks them with Gmail, then saves email.json."""
import getpass, json, os, smtplib
import motion

user = input("Gmail address that sends the alerts: ").strip()
to = input(f"Send alerts to [{user}]: ").strip() or user
cfg = {"user": user, "to": to, "password": getpass.getpass("App password (hidden): ").replace(" ", "")}
try:
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as s:
        s.login(cfg["user"], cfg["password"])
except smtplib.SMTPAuthenticationError:
    raise SystemExit("Gmail refused that address and app password. Nothing was saved.")
with open(motion.CONFIG, "w", encoding="utf-8") as f:
    json.dump(cfg, f)
print("Gmail accepted it. Settings saved.")
if os.path.exists(motion.ONE_TEST):
    print("Now wave at the camera for a couple of seconds to get the one test email.")
print("Alerts are paused for now." if motion.paused() else "Alerts are on.")
