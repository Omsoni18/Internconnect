from datetime import timedelta

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from core.models import UUIDModel


class Interview(UUIDModel):
    class Mode(models.TextChoices):
        VIDEO = "video", "Video call"
        PHONE = "phone", "Phone call"
        IN_PERSON = "in_person", "In person"

    class Status(models.TextChoices):
        SCHEDULED = "scheduled", "Scheduled"
        RESCHEDULE_REQUESTED = "reschedule", "Reschedule requested"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"

    class Response(models.TextChoices):
        PENDING = "pending", "Awaiting response"
        ACCEPTED = "accepted", "Confirmed"
        DECLINED = "declined", "Declined"

    application = models.ForeignKey("applications.Application", on_delete=models.CASCADE, related_name="interviews")
    round_name = models.CharField(max_length=80, default="Interview")
    scheduled_at = models.DateTimeField(db_index=True)
    duration_minutes = models.PositiveSmallIntegerField(
        default=30, validators=[MinValueValidator(10), MaxValueValidator(480)]
    )
    mode = models.CharField(max_length=10, choices=Mode.choices, default=Mode.VIDEO)
    meeting_link = models.URLField(blank=True)
    location = models.CharField(max_length=255, blank=True)
    instructions = models.TextField(max_length=2000, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.SCHEDULED, db_index=True)
    student_response = models.CharField(max_length=10, choices=Response.choices, default=Response.PENDING)
    student_note = models.CharField(max_length=500, blank=True)
    feedback = models.TextField(blank=True, help_text="Private to the company")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)

    class Meta:
        ordering = ["scheduled_at"]
        indexes = [models.Index(fields=["status", "scheduled_at"])]

    def __str__(self):
        return f"{self.round_name} - {self.application}"

    @property
    def ends_at(self):
        return self.scheduled_at + timedelta(minutes=self.duration_minutes)

    @property
    def is_upcoming(self):
        from django.utils import timezone

        return self.status in (self.Status.SCHEDULED, self.Status.RESCHEDULE_REQUESTED) and self.ends_at >= timezone.now()
