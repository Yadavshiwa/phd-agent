"""Sending and logging emails. Nothing here runs unless the user clicks Send."""
import csv
import datetime
import io
import mimetypes
import os
import re
import smtplib
import ssl
from email.message import EmailMessage

LOG = os.path.join("data", "sent_log.csv")
FIELDS = ["date", "to", "subject", "professor", "university"]
DAILY_LIMIT = 40  # Gmail allows more, but a lower cap keeps outreach personal
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def valid_email(addr) -> bool:
    return bool(EMAIL_RE.match((addr or "").strip()))


def read_log():
    if not os.path.exists(LOG):
        return []
    with open(LOG, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _write_rows(rows):
    os.makedirs("data", exist_ok=True)
    with open(LOG, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def log_bytes() -> bytes:
    """Contents of the sent log, for the download button."""
    if not os.path.exists(LOG):
        return (",".join(FIELDS) + "\n").encode()
    with open(LOG, "rb") as f:
        return f.read()


def restore_log(data: bytes) -> int:
    """Merge an uploaded sent_log.csv into the current one. Returns total record count."""
    incoming = list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))
    seen, merged = set(), []
    for r in read_log() + incoming:
        key = (r.get("date"), (r.get("to") or "").strip().lower(), r.get("professor"))
        if key not in seen:
            seen.add(key)
            merged.append(r)
    _write_rows(merged)
    return len(merged)


def log_send(to, subject, professor, university):
    rows = read_log()
    rows.append({"date": datetime.date.today().isoformat(), "to": to.strip(),
                 "subject": subject, "professor": professor, "university": university})
    _write_rows(rows)


def sent_today() -> int:
    today = datetime.date.today().isoformat()
    return sum(1 for r in read_log() if r.get("date") == today)


def days_since_sent(professor, university, to=""):
    """Days since the last email to this professor (matched by name+university or address).
    Returns None if never emailed."""
    p = (professor or "").strip().lower()
    u = (university or "").strip().lower()
    t = (to or "").strip().lower()
    latest = None
    for r in read_log():
        same_prof = (r.get("professor") or "").strip().lower() == p and \
                    (r.get("university") or "").strip().lower() == u
        same_addr = bool(t) and (r.get("to") or "").strip().lower() == t
        if not (same_prof or same_addr):
            continue
        try:
            d = datetime.date.fromisoformat(r.get("date") or "")
        except ValueError:
            continue
        if latest is None or d > latest:
            latest = d
    return None if latest is None else (datetime.date.today() - latest).days


def send_via_gmail(sender, app_password, to, subject, body, attachments=None):
    """attachments: list of (filename, bytes). Uses a Gmail App Password over SSL."""
    if not valid_email(to):
        raise ValueError("The professor's email address looks invalid.")
    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = to.strip()
    msg["Subject"] = subject
    msg.set_content(body)
    for name, data in attachments or []:
        ctype = mimetypes.guess_type(name)[0] or "application/octet-stream"
        maintype, subtype = ctype.split("/", 1)
        msg.add_attachment(data, maintype=maintype, subtype=subtype, filename=name)
    ctx = ssl.create_default_context()
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ctx, timeout=30) as s:
        s.login(sender, app_password.replace(" ", ""))
        s.send_message(msg)
