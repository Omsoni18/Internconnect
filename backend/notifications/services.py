import logging

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction

from .models import Notification

logger = logging.getLogger(__name__)


def notify(recipient, title, message="", link="", kind=Notification.Kind.SYSTEM, sender=None, email=True):
    """Create an in-app notification and (optionally) email it after the transaction commits."""
    if recipient is None or not recipient.is_active:
        return None
    n = Notification.objects.create(
        recipient=recipient, sender=sender, kind=kind, title=title[:150], message=message, link=link
    )
    if email and recipient.email and recipient.email_notifications:
        body = f"{message}\n\n{settings.FRONTEND_URL}{link}" if link else message
        to = recipient.email

        def _send():
            try:
                send_mail(f"[InternConnect] {title}", body, settings.DEFAULT_FROM_EMAIL, [to], fail_silently=False)
            except Exception:  # email failure must never break the request
                logger.exception("Failed to send notification email to %s", to)

        transaction.on_commit(_send)
    return n


def notify_many(recipients, *args, **kwargs):
    return [notify(r, *args, **kwargs) for r in recipients]
