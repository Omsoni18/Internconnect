import uuid

from django.conf import settings
from django.db import models


class TimeStampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class UUIDModel(TimeStampedModel):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    class Meta:
        abstract = True


class City(models.Model):
    """Indian city reference data with coordinates (used for distance search)."""

    name = models.CharField(max_length=100)
    state = models.CharField(max_length=100, db_index=True)
    latitude = models.DecimalField(max_digits=9, decimal_places=6)
    longitude = models.DecimalField(max_digits=9, decimal_places=6)
    osm_imported_at = models.DateTimeField(null=True, blank=True, editable=False,
                                           help_text="Last successful OpenStreetMap office import for this city")

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "cities"
        constraints = [models.UniqueConstraint(fields=["name", "state"], name="uniq_city_state")]

    def __str__(self):
        return f"{self.name}, {self.state}"


class Report(UUIDModel):
    """A complaint raised by any user against a company or internship listing."""

    class TargetType(models.TextChoices):
        COMPANY = "company", "Company"
        INTERNSHIP = "internship", "Internship"

    class Reason(models.TextChoices):
        FAKE = "fake", "Fake or fraudulent"
        FEE = "fee", "Asks for money / registration fee"
        MISLEADING = "misleading", "Misleading information"
        HARASSMENT = "harassment", "Harassment or abuse"
        SPAM = "spam", "Spam"
        OTHER = "other", "Other"

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        RESOLVED = "resolved", "Resolved - action taken"
        DISMISSED = "dismissed", "Dismissed"

    reporter = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reports_made")
    target_type = models.CharField(max_length=20, choices=TargetType.choices)
    company = models.ForeignKey(
        "companies.CompanyProfile", on_delete=models.CASCADE, null=True, blank=True, related_name="reports"
    )
    internship = models.ForeignKey(
        "internships.Internship", on_delete=models.CASCADE, null=True, blank=True, related_name="reports"
    )
    reason = models.CharField(max_length=20, choices=Reason.choices)
    description = models.TextField(max_length=2000)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN, db_index=True)
    resolution_notes = models.TextField(blank=True)
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="reports_resolved"
    )
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["status", "target_type"])]
        constraints = [
            models.CheckConstraint(
                condition=(models.Q(target_type="company", company__isnull=False))
                | (models.Q(target_type="internship", internship__isnull=False)),
                name="report_has_target",
            )
        ]

    def __str__(self):
        return f"Report<{self.get_reason_display()}> on {self.target_type}"

    @property
    def target(self):
        return self.company if self.target_type == self.TargetType.COMPANY else self.internship


class AuditLog(models.Model):
    """Immutable record of security- and moderation-relevant actions."""

    id = models.BigAutoField(primary_key=True)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="audit_logs"
    )
    action = models.CharField(max_length=80, db_index=True)
    target_type = models.CharField(max_length=60, blank=True)
    target_id = models.CharField(max_length=64, blank=True)
    target_repr = models.CharField(max_length=255, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["target_type", "target_id"])]

    def __str__(self):
        return f"{self.created_at:%Y-%m-%d %H:%M} {self.action}"
