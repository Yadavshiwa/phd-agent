"""Sending and logging emails. Nothing here runs unless you click Send."""
import csv
import datetime
import os
import re
import smtplib
import ssl
from email.message import EmailMessage
from urllib.parse import quote

LOG = os.path.join("data", "sent_log.csv")
DAILY_LIMIT = 15
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def valid_email(addr: str) -> bool:
    return bool(EMAIL_RE.match((addr or "").strip()))


def gmail_compose_link(to: str, subject: str, body: str) -> str:
    """Opens a pre-filled Gmail compose window. You attach the resume and click Send yourself."""
    return ("https://mail.google.com/mail/?view=cm&fs=1"
            f"&to={quote(to)}&su={quote(subject)}&body={quote(body)}")


def _read_log():
    if not os.path.exists(LOG):
        return []
    with open(LOG, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def sent_today() -> int:
    today = datetime.date.today().isoformat()
    return sum(1 for r in _read_log() if r["date"] == today)


def already_sent(to: str) -> bool:
    return any(r["to"].lower() == to.strip().lower() for r in _read_log())


def log_send(to, subject, professor, university):
    os.makedirs("data", exist_ok=True)
    new = not os.path.exists(LOG)
    with open(LOG, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["date", "to", "subject", "professor", "university"])
        w.writerow([datetime.date.today().isoformat(), to.strip(), subject, professor, university])


def send_via_gmail(sender, app_password, to, subject, body, attachment=None):
    """attachment: (filename, bytes) or None. Uses a Gmail App Password over SSL."""
    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = to.strip()
    msg["Subject"] = subject
    msg.set_content(body)
    if attachment:
        name, data = attachment
        msg.add_attachment(data, maintype="application", subtype="octet-stream", filename=name)
    ctx = ssl.create_default_context()
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ctx, timeout=30) as s:
        s.login(sender, app_password.replace(" ", ""))
        s.send_message(msg)
