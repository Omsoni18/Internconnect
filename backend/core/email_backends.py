"""Email over HTTPS for hosts that block SMTP ports (e.g. Render's free plan).

Enable with BREVO_API_KEY (Brevo free plan: 300 emails/day). DEFAULT_FROM_EMAIL must be a
sender address you verified in Brevo (Senders, domains & dedicated IPs -> Senders).
"""
import json
import logging
import urllib.error
import urllib.request
from email.utils import parseaddr

from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend

logger = logging.getLogger(__name__)
BREVO_URL = "https://api.brevo.com/v3/smtp/email"


class BrevoAPIBackend(BaseEmailBackend):
    def send_messages(self, email_messages):
        sent = 0
        for msg in email_messages or []:
            name, addr = parseaddr(msg.from_email or settings.DEFAULT_FROM_EMAIL)
            payload = {
                "sender": {"email": addr, **({"name": name} if name else {})},
                "to": [{"email": parseaddr(t)[1]} for t in msg.to],
                "subject": msg.subject,
                "textContent": msg.body,
            }
            for content, mimetype in getattr(msg, "alternatives", []) or []:
                if mimetype == "text/html":
                    payload["htmlContent"] = content
            if msg.cc:
                payload["cc"] = [{"email": parseaddr(t)[1]} for t in msg.cc]
            if msg.bcc:
                payload["bcc"] = [{"email": parseaddr(t)[1]} for t in msg.bcc]
            if msg.reply_to:
                payload["replyTo"] = {"email": parseaddr(msg.reply_to[0])[1]}
            req = urllib.request.Request(BREVO_URL, data=json.dumps(payload).encode(), method="POST", headers={
                "api-key": settings.BREVO_API_KEY, "Content-Type": "application/json", "Accept": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=settings.EMAIL_TIMEOUT):
                    sent += 1
            except urllib.error.HTTPError as exc:
                detail = exc.read()[:300]
                logger.error("Brevo rejected email to %s: %s %s", payload["to"], exc.code, detail)
                if not self.fail_silently:
                    raise
            except Exception as exc:
                logger.error("Brevo unreachable: %s", exc)
                if not self.fail_silently:
                    raise
        return sent
