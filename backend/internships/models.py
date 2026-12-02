from django.conf import settings
from django.contrib.postgres.indexes import GinIndex
from django.contrib.postgres.search import SearchVector, SearchVectorField
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify

from core.models import TimeStampedModel, UUIDModel


class Category(TimeStampedModel):
    """Academic field / internship domain (Engineering, Finance, Law ...)."""

    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(max_length=110, unique=True)
    icon = models.CharField(max_length=50, default="briefcase", help_text="Bootstrap Icons name")
    description = models.CharField(max_length=255, blank=True)
    is_active = models.BooleanField(default=True)
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["order", "name"]
        verbose_name_plural = "categories"

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)


class Skill(TimeStampedModel):
    name = models.CharField(max_length=80, unique=True)
    slug = models.SlugField(max_length=90, unique=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)[:90] or "skill"
        super().save(*args, **kwargs)

    @classmethod
    def from_names(cls, names):
        """Get-or-create skills from free text names (case-insensitive)."""
        skills = []
        for raw in names:
            name = " ".join(raw.split())[:80]
            if not name:
                continue
            skill = cls.objects.filter(name__iexact=name).first()
            if skill is None:
                slug = slugify(name)[:90] or "skill"
                base, i = slug, 2
                while cls.objects.filter(slug=slug).exists():
                    slug = f"{base[:85]}-{i}"
                    i += 1
                skill = cls.objects.create(name=name, slug=slug)
            skills.append(skill)
        return skills


class InternshipQuerySet(models.QuerySet):
    def live(self):
        """Published, not removed, deadline not passed, from an active company."""
        today = timezone.localdate()
        return self.filter(
            status=Internship.Status.PUBLISHED,
            moderation=Internship.Moderation.APPROVED,
            deadline__gte=today,
            company__user__is_active=True,
            company__is_suspended=False,
        )


def _lpa(n):
    """Annual INR -> '4.5' (lakh per annum)."""
    v = n / 100000
    return f"{v:.1f}".rstrip("0").rstrip(".")


class Internship(UUIDModel):
    """An opportunity a company publishes: an internship or a job vacancy (``kind``).

    Both share search, applications, interviews and moderation; pay is a monthly stipend for
    internships and an annual salary (CTC) for jobs.
    """

    class Kind(models.TextChoices):
        INTERNSHIP = "internship", "Internship"
        JOB = "job", "Job"

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PUBLISHED = "published", "Published"
        PAUSED = "paused", "Paused"
        CLOSED = "closed", "Closed"

    class Moderation(models.TextChoices):
        APPROVED = "approved", "Approved"
        FLAGGED = "flagged", "Flagged for review"
        REMOVED = "removed", "Removed by admin"

    class WorkMode(models.TextChoices):
        ONSITE = "onsite", "On-site"
        HYBRID = "hybrid", "Hybrid"
        REMOTE = "remote", "Remote"

    class Type(models.TextChoices):
        FULL_TIME = "full_time", "Full-time"
        PART_TIME = "part_time", "Part-time"
        CONTRACT = "contract", "Contract"
        TEMPORARY = "temporary", "Temporary"
        FREELANCE = "freelance", "Freelance"
        APPRENTICESHIP = "apprenticeship", "Apprenticeship"

    MAX_QUESTIONS = 5

    class Qualification(models.TextChoices):
        ANY = "any", "Any"
        HSC = "hsc", "12th pass"
        DIPLOMA = "diploma", "Diploma"
        UG = "ug", "Undergraduate (pursuing / completed)"
        PG = "pg", "Postgraduate (pursuing / completed)"

    class Experience(models.TextChoices):
        FRESHER = "fresher", "Freshers welcome"
        SOME = "some", "Some prior experience (0-6 months)"
        EXPERIENCED = "experienced", "6+ months experience"
        YEARS_1_3 = "1_3", "1-3 years"
        YEARS_3_PLUS = "3_plus", "3+ years"

    kind = models.CharField(max_length=12, choices=Kind.choices, default=Kind.INTERNSHIP, db_index=True)
    company = models.ForeignKey("companies.CompanyProfile", on_delete=models.CASCADE, related_name="internships")
    branch = models.ForeignKey("companies.CompanyBranch", on_delete=models.SET_NULL, null=True, blank=True,
                               related_name="listings", help_text="Office this role is based at")
    locations = models.ManyToManyField("companies.CompanyBranch", blank=True, related_name="extra_listings",
                                       help_text="Other offices hiring for this role; the applicant picks one")
    title = models.CharField(max_length=150)
    department = models.CharField(max_length=100, blank=True, help_text="e.g. Engineering, Finance, Legal")
    slug = models.SlugField(max_length=170)
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="internships")
    description = models.TextField(max_length=8000)
    responsibilities = models.TextField(max_length=4000, blank=True)
    requirements = models.TextField(max_length=4000, blank=True)
    perks = models.CharField(max_length=300, blank=True, help_text="Comma separated, e.g. Certificate, PPO, Flexible hours")
    learning_outcomes = models.TextField(max_length=2000, blank=True, help_text="What the intern / hire will learn")
    working_hours = models.CharField(max_length=120, blank=True, help_text="e.g. Mon-Fri, 10am-6pm")
    questions = models.JSONField(default=list, blank=True,
                                 help_text="Up to 5 screening questions every applicant answers")
    show_recruiter = models.BooleanField(default=False,
                                         help_text="Show the company's recruiter name and public email on the listing")
    skills = models.ManyToManyField(Skill, blank=True, related_name="internships")

    city = models.ForeignKey("core.City", on_delete=models.PROTECT, null=True, blank=True, related_name="internships")
    address = models.CharField(max_length=255, blank=True)
    work_mode = models.CharField(max_length=10, choices=WorkMode.choices, default=WorkMode.ONSITE, db_index=True)
    internship_type = models.CharField(max_length=16, choices=Type.choices, default=Type.FULL_TIME)

    is_paid = models.BooleanField(default=True, db_index=True)
    stipend_min = models.PositiveIntegerField(default=0, help_text="Monthly, in INR")
    stipend_max = models.PositiveIntegerField(default=0, help_text="Monthly, in INR")
    salary_min = models.PositiveIntegerField(default=0, help_text="Jobs: annual CTC in INR")
    salary_max = models.PositiveIntegerField(default=0, help_text="Jobs: annual CTC in INR")
    duration_months = models.PositiveSmallIntegerField(null=True, blank=True,
                                                       validators=[MinValueValidator(1), MaxValueValidator(24)])
    openings = models.PositiveSmallIntegerField(default=1, validators=[MinValueValidator(1), MaxValueValidator(1000)])
    qualification = models.CharField(max_length=10, choices=Qualification.choices, default=Qualification.ANY)
    experience = models.CharField(max_length=12, choices=Experience.choices, default=Experience.FRESHER)
    start_date = models.DateField(null=True, blank=True)
    deadline = models.DateField(db_index=True)

    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT, db_index=True)
    moderation = models.CharField(max_length=10, choices=Moderation.choices, default=Moderation.APPROVED, db_index=True)
    moderation_note = models.CharField(max_length=500, blank=True)
    published_at = models.DateTimeField(null=True, blank=True, db_index=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    views_count = models.PositiveIntegerField(default=0)

    search_vector = SearchVectorField(null=True, editable=False)

    objects = InternshipQuerySet.as_manager()

    class Meta:
        ordering = ["-published_at", "-created_at"]
        indexes = [
            GinIndex(fields=["search_vector"], name="internship_search_gin"),
            models.Index(fields=["status", "moderation", "deadline"], name="internship_live_idx"),
            models.Index(fields=["stipend_max"]),
            models.Index(fields=["company", "status"]),
        ]
        constraints = [
            models.CheckConstraint(condition=models.Q(stipend_max__gte=models.F("stipend_min")), name="stipend_range_valid"),
            models.CheckConstraint(condition=models.Q(salary_max__gte=models.F("salary_min")), name="salary_range_valid"),
        ]

    def __str__(self):
        return f"{self.title} @ {self.company.name}"

    def clean(self):
        if self.kind == self.Kind.JOB:
            if self.salary_max <= 0:
                raise ValidationError({"salary_max": "Jobs need a salary (annual CTC)."})
            if self.salary_max < self.salary_min:
                raise ValidationError({"salary_max": "Maximum salary must be at least the minimum."})
            self.is_paid, self.stipend_min, self.stipend_max, self.duration_months = True, 0, 0, None
        else:
            self.salary_min = self.salary_max = 0
            if not self.duration_months:
                raise ValidationError({"duration_months": "Internships need a duration."})
        if self.is_paid and self.kind == self.Kind.INTERNSHIP and self.stipend_max <= 0:
            raise ValidationError({"stipend_max": "Paid internships need a stipend amount."})
        if not self.is_paid:
            self.stipend_min = self.stipend_max = 0
        if self.stipend_max < self.stipend_min:
            raise ValidationError({"stipend_max": "Maximum stipend must be at least the minimum."})
        if self.work_mode != self.WorkMode.REMOTE and not self.city_id:
            raise ValidationError({"city": "On-site and hybrid roles need a city."})
        qs = [q.strip() for q in (self.questions or []) if isinstance(q, str) and q.strip()]
        if len(qs) > self.MAX_QUESTIONS or any(len(q) > 300 for q in qs):
            raise ValidationError({"questions": f"Up to {self.MAX_QUESTIONS} questions of at most 300 characters."})
        self.questions = qs
        if self.start_date and self.deadline and self.start_date < self.deadline:
            raise ValidationError({"start_date": "Start date should be on or after the application deadline."})

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.title)[:170] or self.kind
        if self.status == self.Status.PUBLISHED and not self.published_at:
            self.published_at = timezone.now()
        super().save(*args, **kwargs)

    def refresh_search_vector(self):
        """Rebuild the weighted full-text vector (title > skills/category/company > description)."""
        skills = " ".join(self.skills.values_list("name", flat=True))
        Internship.objects.filter(pk=self.pk).update(
            search_vector=SearchVector(models.Value(self.title), weight="A", config="english")
            + SearchVector(models.Value(skills), weight="B", config="english")
            + SearchVector(models.Value(self.category.name), weight="B", config="english")
            + SearchVector(models.Value(self.company.name), weight="B", config="english")
            + SearchVector(models.Value(self.city.name if self.city else "Remote"), weight="C", config="english")
            + SearchVector(models.Value(f"{self.description} {self.requirements}"), weight="D", config="english")
        )

    def get_absolute_url(self):
        return reverse("internships:detail", kwargs={"pk": self.pk, "slug": self.slug})

    @property
    def is_live(self):
        return (
            self.status == self.Status.PUBLISHED
            and self.moderation == self.Moderation.APPROVED
            and self.deadline >= timezone.localdate()
        )

    @property
    def is_expired(self):
        return self.deadline < timezone.localdate()

    @property
    def stipend_display(self):
        """Pay as shown to students: monthly stipend (internships) or annual salary (jobs)."""
        if self.kind == self.Kind.JOB:
            if self.salary_min and self.salary_min != self.salary_max:
                return f"₹{_lpa(self.salary_min)} - {_lpa(self.salary_max)} LPA"
            return f"₹{_lpa(self.salary_max)} LPA"
        if not self.is_paid:
            return "Unpaid"
        if self.stipend_min and self.stipend_min != self.stipend_max:
            return f"₹{self.stipend_min:,} - ₹{self.stipend_max:,} /month"
        return f"₹{self.stipend_max:,} /month"

    @property
    def location_display(self):
        if self.work_mode == self.WorkMode.REMOTE:
            return "Remote"
        base = f"{self.city.name}, {self.city.state}" if self.city else "-"
        return f"{self.branch.name} · {base}" if self.branch_id and self.branch else base

    def office_choices(self):
        """Offices an applicant can choose between (primary branch first, then extra locations)."""
        offices = [self.branch] if self.branch_id else []
        if self.pk:
            offices += [b for b in self.locations.select_related("city").all() if b.pk != self.branch_id]
        return offices

    @property
    def perks_list(self):
        return [p.strip() for p in self.perks.split(",") if p.strip()]

    @property
    def days_left(self):
        return (self.deadline - timezone.localdate()).days


class SavedInternship(TimeStampedModel):
    student = models.ForeignKey("students.StudentProfile", on_delete=models.CASCADE, related_name="saved")
    internship = models.ForeignKey(Internship, on_delete=models.CASCADE, related_name="saved_by")

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["student", "internship"], name="uniq_saved_internship")]

    def __str__(self):
        return f"{self.student} saved {self.internship}"
