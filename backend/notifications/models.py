from django.conf import settings
from django.db import models

from core.models import UUIDModel


class Notification(UUIDModel):
    class Kind(models.TextChoices):
        APPLICATION = "application", "Application"
        INTERVIEW = "interview", "Interview"
        MESSAGE = "message", "Message"
        VERIFICATION = "verification", "Verification"
        LISTING = "listing", "Listing"
        SYSTEM = "system", "System"

    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    kind = models.CharField(max_length=20, choices=Kind.choices, default=Kind.SYSTEM)
    title = models.CharField(max_length=150)
    message = models.TextField(max_length=2000, blank=True)
    link = models.CharField(max_length=300, blank=True)
    is_read = models.BooleanField(default=False)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["recipient", "is_read", "-created_at"])]

    def __str__(self):
        return self.title

    @property
    def icon(self):
        return {
            "application": "file-earmark-text",
            "interview": "calendar-event",
            "message": "chat-left-text",
            "verification": "patch-check",
            "listing": "megaphone",
            "system": "bell",
        }[self.kind]
