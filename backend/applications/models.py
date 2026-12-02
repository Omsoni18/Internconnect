from django.conf import settings
from django.db import models

from core.models import TimeStampedModel, UUIDModel


class Application(UUIDModel):
    class Status(models.TextChoices):
        APPLIED = "applied", "Applied"
        IN_REVIEW = "in_review", "Under review"
        SHORTLISTED = "shortlisted", "Shortlisted"
        INTERVIEW = "interview", "Interview scheduled"
        SELECTED = "selected", "Selected"
        REJECTED = "rejected", "Not selected"
        WITHDRAWN = "withdrawn", "Withdrawn"

    # Transitions a company may make from each state.
    COMPANY_TRANSITIONS = {
        Status.APPLIED: {Status.IN_REVIEW, Status.SHORTLISTED, Status.REJECTED},
        Status.IN_REVIEW: {Status.SHORTLISTED, Status.REJECTED},
        Status.SHORTLISTED: {Status.INTERVIEW, Status.SELECTED, Status.REJECTED},
        Status.INTERVIEW: {Status.SELECTED, Status.REJECTED, Status.SHORTLISTED},
        Status.SELECTED: set(),
        Status.REJECTED: set(),
        Status.WITHDRAWN: set(),
    }
    ACTIVE_STATUSES = [Status.APPLIED, Status.IN_REVIEW, Status.SHORTLISTED, Status.INTERVIEW]
    PIPELINE = [Status.APPLIED, Status.IN_REVIEW, Status.SHORTLISTED, Status.INTERVIEW, Status.SELECTED]

    student = models.ForeignKey("students.StudentProfile", on_delete=models.CASCADE, related_name="applications")
    internship = models.ForeignKey("internships.Internship", on_delete=models.CASCADE, related_name="applications")
    resume = models.ForeignKey("students.Resume", on_delete=models.PROTECT, related_name="applications")
    cover_letter = models.TextField(max_length=3000, blank=True)
    availability = models.CharField(max_length=200, blank=True, help_text="When can you join?")
    branch = models.ForeignKey("companies.CompanyBranch", on_delete=models.SET_NULL, null=True, blank=True,
                               related_name="applications", help_text="Office the student chose (multi-office roles)")
    answers = models.JSONField(default=list, blank=True, help_text="Answers to the listing's screening questions")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.APPLIED, db_index=True)
    company_notes = models.TextField(blank=True, help_text="Private to the company")
    status_changed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["student", "internship"], name="one_application_per_internship")]
        indexes = [models.Index(fields=["internship", "status"])]

    def __str__(self):
        return f"{self.student} → {self.internship.title}"

    def can_transition(self, new_status):
        return new_status in self.COMPANY_TRANSITIONS.get(self.status, set())

    @property
    def is_active(self):
        return self.status in self.ACTIVE_STATUSES

    @property
    def pipeline_index(self):
        try:
            return self.PIPELINE.index(self.status)
        except ValueError:
            return -1

    @property
    def status_badge(self):
        return {
            "applied": "secondary",
            "in_review": "info",
            "shortlisted": "primary",
            "interview": "accent",
            "selected": "success",
            "rejected": "danger",
            "withdrawn": "light",
        }[self.status]


class ApplicationStatusHistory(TimeStampedModel):
    application = models.ForeignKey(Application, on_delete=models.CASCADE, related_name="history")
    from_status = models.CharField(max_length=12, choices=Application.Status.choices, blank=True)
    to_status = models.CharField(max_length=12, choices=Application.Status.choices)
    changed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    note = models.CharField(max_length=500, blank=True)

    class Meta:
        ordering = ["created_at"]
        verbose_name_plural = "application status history"
