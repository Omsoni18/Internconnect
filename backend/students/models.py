from django.conf import settings
from django.contrib.postgres.fields import ArrayField
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone

from core.models import TimeStampedModel, UUIDModel
from core.storage import get_private_storage
from core.validators import RandomFilename, validate_image, validate_resume


def current_year():
    return timezone.now().year


class StudentProfile(UUIDModel):
    class Gender(models.TextChoices):
        FEMALE = "female", "Female"
        MALE = "male", "Male"
        OTHER = "other", "Other"

    class PaidPreference(models.TextChoices):
        ANY = "any", "Paid or unpaid"
        PAID = "paid", "Paid only"
        UNPAID = "unpaid", "Unpaid is fine"

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="student_profile")
    photo = models.ImageField(upload_to=RandomFilename("students/photos"), blank=True, validators=[validate_image])
    headline = models.CharField(max_length=140, blank=True, help_text="e.g. Final-year B.Com student interested in finance")
    bio = models.TextField(max_length=1500, blank=True)
    date_of_birth = models.DateField(null=True, blank=True)
    gender = models.CharField(max_length=12, choices=Gender.choices, blank=True)
    city = models.ForeignKey("core.City", on_delete=models.SET_NULL, null=True, blank=True, related_name="students")
    linkedin_url = models.URLField(blank=True)
    portfolio_url = models.URLField(blank=True)

    skills = models.ManyToManyField("internships.Skill", blank=True, related_name="students")

    # Internship preferences
    preferred_categories = models.ManyToManyField("internships.Category", blank=True, related_name="interested_students")
    preferred_city = models.ForeignKey(
        "core.City", on_delete=models.SET_NULL, null=True, blank=True, related_name="preferred_by"
    )
    search_radius_km = models.PositiveSmallIntegerField(
        default=25, validators=[MinValueValidator(1), MaxValueValidator(500)], help_text="Nearby locations radius"
    )
    preferred_work_modes = ArrayField(models.CharField(max_length=10), default=list, blank=True)
    preferred_duration_months = models.PositiveSmallIntegerField(
        null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(24)]
    )
    paid_preference = models.CharField(max_length=10, choices=PaidPreference.choices, default=PaidPreference.ANY)
    expected_stipend = models.PositiveIntegerField(null=True, blank=True, help_text="Monthly, in INR")
    # Personal places for distances and directions on the map. Optional, visible only to the student.
    home_label = models.CharField(max_length=120, blank=True)
    home_lat = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    home_lng = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    college_label = models.CharField(max_length=120, blank=True)
    college_lat = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    college_lng = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    available_from = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.user.get_full_name()

    @property
    def completion(self):
        """Profile completeness percentage shown on the dashboard."""
        checks = [
            bool(self.user.full_name),
            bool(self.headline),
            bool(self.city_id),
            self.educations.exists(),
            self.skills.exists(),
            self.resumes.exists(),
            self.preferred_categories.exists(),
            bool(self.preferred_city_id or "remote" in self.preferred_work_modes),
            bool(self.available_from),
            self.projects.exists() or self.experiences.exists(),
        ]
        return int(100 * sum(checks) / len(checks))

    @property
    def default_resume(self):
        return self.resumes.filter(is_default=True).first() or self.resumes.first()


class Education(TimeStampedModel):
    class Level(models.TextChoices):
        SSC = "ssc", "10th"
        HSC = "hsc", "12th"
        DIPLOMA = "diploma", "Diploma"
        UG = "ug", "Undergraduate"
        PG = "pg", "Postgraduate"
        PHD = "phd", "Doctorate"

    student = models.ForeignKey(StudentProfile, on_delete=models.CASCADE, related_name="educations")
    level = models.CharField(max_length=10, choices=Level.choices)
    institution = models.CharField(max_length=200)
    degree = models.CharField(max_length=120, blank=True,
                              help_text="e.g. B.Tech, B.Com, MBA, B.Pharm, LLB (optional for 10th / 12th)")
    field_of_study = models.CharField(max_length=120, blank=True)
    # 10th / 12th only record the year of passing (end_year); start_year is left empty for them.
    start_year = models.PositiveSmallIntegerField(
        null=True, blank=True, validators=[MinValueValidator(1970), MaxValueValidator(2100)])
    end_year = models.PositiveSmallIntegerField(
        null=True, blank=True, validators=[MinValueValidator(1970), MaxValueValidator(2100)],
        help_text="Year of passing (expected or actual)"
    )
    grade = models.CharField("result", max_length=30, blank=True, help_text="Result: percentage, CGPA or grade")
    is_current = models.BooleanField(default=False)

    SCHOOL_LEVELS = ("ssc", "hsc")

    class Meta:
        # Current studies first, then most recent year of passing.
        ordering = [models.F("end_year").desc(nulls_first=True), models.F("start_year").desc(nulls_last=True)]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(end_year__isnull=True) | models.Q(start_year__isnull=True)
                | models.Q(end_year__gte=models.F("start_year")),
                name="education_years_valid",
            )
        ]

    def __str__(self):
        return f"{self.degree or self.get_level_display()} - {self.institution}"


class Certification(TimeStampedModel):
    student = models.ForeignKey(StudentProfile, on_delete=models.CASCADE, related_name="certifications")
    name = models.CharField(max_length=150)
    issuer = models.CharField(max_length=150)
    issued_on = models.DateField(null=True, blank=True)
    credential_url = models.URLField(blank=True)

    class Meta:
        ordering = ["-issued_on", "-created_at"]

    def __str__(self):
        return self.name


class Project(TimeStampedModel):
    student = models.ForeignKey(StudentProfile, on_delete=models.CASCADE, related_name="projects")
    title = models.CharField(max_length=150)
    description = models.TextField(max_length=2000)
    url = models.URLField(blank=True)
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["-start_date", "-created_at"]

    def __str__(self):
        return self.title


class Experience(TimeStampedModel):
    student = models.ForeignKey(StudentProfile, on_delete=models.CASCADE, related_name="experiences")
    organisation = models.CharField(max_length=150)
    role = models.CharField(max_length=120)
    description = models.TextField(max_length=2000, blank=True)
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    is_current = models.BooleanField(default=False)

    class Meta:
        ordering = ["-start_date"]

    def __str__(self):
        return f"{self.role} at {self.organisation}"


class Resume(UUIDModel):
    student = models.ForeignKey(StudentProfile, on_delete=models.CASCADE, related_name="resumes")
    title = models.CharField(max_length=100, default="My resume")
    file = models.FileField(
        upload_to=RandomFilename("resumes"), storage=get_private_storage, validators=[validate_resume]
    )
    original_filename = models.CharField(max_length=255)
    content_type = models.CharField(max_length=100)
    size = models.PositiveIntegerField()
    is_default = models.BooleanField(default=False)

    class Meta:
        ordering = ["-is_default", "-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["student"], condition=models.Q(is_default=True), name="one_default_resume_per_student"
            )
        ]

    def __str__(self):
        return self.title

    def make_default(self):
        Resume.objects.filter(student=self.student, is_default=True).exclude(pk=self.pk).update(is_default=False)
        self.is_default = True
        self.save(update_fields=["is_default", "updated_at"])


# ------------------------------------------------------------------ saved places (map)

class FavouriteCompany(TimeStampedModel):
    student = models.ForeignKey(StudentProfile, on_delete=models.CASCADE, related_name="favourite_companies")
    company = models.ForeignKey("companies.CompanyProfile", on_delete=models.CASCADE, related_name="favourited_by")
    note = models.CharField(max_length=500, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["student", "company"], name="uniq_favourite_company")]


class SavedList(UUIDModel, TimeStampedModel):
    """A student's own collection of companies, opportunities and places, optionally shared by link."""

    student = models.ForeignKey(StudentProfile, on_delete=models.CASCADE, related_name="saved_lists")
    name = models.CharField(max_length=80)
    description = models.CharField(max_length=300, blank=True)
    # Set only while the list is shared; anyone with the link can view (read-only).
    share_token = models.CharField(max_length=32, unique=True, null=True, blank=True)

    class Meta:
        ordering = ["-updated_at"]
        constraints = [models.UniqueConstraint(fields=["student", "name"], name="uniq_list_name_per_student")]

    def __str__(self):
        return self.name


class SavedListItem(TimeStampedModel):
    class Kind(models.TextChoices):
        COMPANY = "company", "Company"
        OPPORTUNITY = "opportunity", "Internship or job"
        PLACE = "place", "Place"

    saved_list = models.ForeignKey(SavedList, on_delete=models.CASCADE, related_name="items")
    kind = models.CharField(max_length=12, choices=Kind.choices)
    company = models.ForeignKey("companies.CompanyProfile", on_delete=models.CASCADE, null=True, blank=True, related_name="+")
    internship = models.ForeignKey("internships.Internship", on_delete=models.CASCADE, null=True, blank=True, related_name="+")
    # A map place (OSM office, college, searched address): stored by name and position.
    label = models.CharField(max_length=200, blank=True)
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    note = models.CharField(max_length=500, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(name="list_item_has_target", condition=(
                models.Q(kind="company", company__isnull=False) | models.Q(kind="opportunity", internship__isnull=False)
                | models.Q(kind="place", latitude__isnull=False, longitude__isnull=False))),
        ]


class SavedRoute(TimeStampedModel):
    student = models.ForeignKey(StudentProfile, on_delete=models.CASCADE, related_name="saved_routes")
    name = models.CharField(max_length=80)
    from_label = models.CharField(max_length=200)
    from_lat = models.DecimalField(max_digits=9, decimal_places=6)
    from_lng = models.DecimalField(max_digits=9, decimal_places=6)
    to_label = models.CharField(max_length=200)
    to_lat = models.DecimalField(max_digits=9, decimal_places=6)
    to_lng = models.DecimalField(max_digits=9, decimal_places=6)
    mode = models.CharField(max_length=4, choices=[("car", "Drive"), ("bike", "Cycle"), ("foot", "Walk")], default="car")
    # The map link that reopens it (company slug or place id), kept so the route opens on the right panel.
    target = models.CharField(max_length=120, blank=True)

    class Meta:
        ordering = ["-created_at"]
