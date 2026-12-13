"""Sending emails. Nothing here runs unless the user clicks Send."""
import mimetypes
import smtplib
import ssl
from email.message import EmailMessage

from auth import valid_email

DAILY_LIMIT = 40  # per account; a lower cap keeps outreach personal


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
