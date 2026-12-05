from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.db.models import Avg
from django.urls import reverse
from django.utils.text import slugify

from core.models import UUIDModel
from core.storage import get_private_storage
from core.validators import RandomFilename, validate_document, validate_image

gstin_validator = RegexValidator(
    r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$", "Enter a valid 15-character GSTIN."
)
cin_validator = RegexValidator(r"^[LU][0-9]{5}[A-Z]{2}[0-9]{4}[A-Z]{3}[0-9]{6}$", "Enter a valid 21-character CIN.")


class CompanyProfile(UUIDModel):
    class Size(models.TextChoices):
        S1 = "1-10", "1-10 employees"
        S2 = "11-50", "11-50 employees"
        S3 = "51-200", "51-200 employees"
        S4 = "201-1000", "201-1,000 employees"
        S5 = "1000+", "1,000+ employees"

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="company_profile")
    name = models.CharField(max_length=150, db_index=True)
    slug = models.SlugField(max_length=170, unique=True)
    logo = models.ImageField(upload_to=RandomFilename("companies/logos"), blank=True, validators=[validate_image])
    cover_image = models.ImageField(upload_to=RandomFilename("companies/covers"), blank=True)
    tagline = models.CharField(max_length=160, blank=True)
    specialization = models.CharField(max_length=200, blank=True, help_text="e.g. Fintech APIs, Corporate law, Hospital pharmacy")
    description = models.TextField(max_length=5000, blank=True)
    industry = models.ForeignKey(
        "internships.Category", on_delete=models.SET_NULL, null=True, blank=True, related_name="companies"
    )
    website = models.URLField(blank=True)
    company_size = models.CharField(max_length=10, choices=Size.choices, blank=True)
    founded_year = models.PositiveSmallIntegerField(
        null=True, blank=True, validators=[MinValueValidator(1800), MaxValueValidator(2100)]
    )
    city = models.ForeignKey("core.City", on_delete=models.SET_NULL, null=True, blank=True, related_name="companies")
    address = models.CharField(max_length=255, blank=True)
    # Exact office pin for the public map. Optional: without it the company is shown at its city centre.
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    address_public = models.BooleanField(
        default=False, help_text="Show the street address on the public page and map (used for directions).")
    contact_name = models.CharField(max_length=120, blank=True)
    contact_phone = models.CharField(max_length=16, blank=True)
    public_email = models.EmailField(blank=True, help_text="Shown publicly for candidate questions")
    public_phone = models.CharField(max_length=16, blank=True)
    linkedin_url = models.URLField(blank=True)
    twitter_url = models.URLField(blank=True)
    instagram_url = models.URLField(blank=True)
    facebook_url = models.URLField(blank=True)
    youtube_url = models.URLField(blank=True)
    is_verified = models.BooleanField(default=False, db_index=True)
    is_suspended = models.BooleanField(default=False, db_index=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "company"
        verbose_name_plural = "companies"

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.name)[:160] or "company"
            slug, i = base, 2
            while CompanyProfile.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug = f"{base}-{i}"
                i += 1
            self.slug = slug
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("companies:public_profile", kwargs={"slug": self.slug})

    @property
    def average_rating(self):
        return self.reviews.filter(is_visible=True).aggregate(avg=Avg("rating"))["avg"]

    @property
    def latest_verification(self):
        return self.verifications.order_by("-created_at").first()

    @property
    def can_publish(self):
        return self.is_verified and not self.is_suspended


class CompanyVerification(UUIDModel):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending review"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    class DocType(models.TextChoices):
        GST = "gst", "GST registration certificate"
        COI = "coi", "Certificate of incorporation"
        MSME = "msme", "Udyam / MSME certificate"
        SHOP = "shop", "Shop & establishment licence"
        OTHER = "other", "Other government registration"

    company = models.ForeignKey(CompanyProfile, on_delete=models.CASCADE, related_name="verifications")
    legal_name = models.CharField(max_length=200)
    gstin = models.CharField("GSTIN", max_length=15, blank=True, validators=[gstin_validator])
    cin = models.CharField("CIN", max_length=21, blank=True, validators=[cin_validator])
    document_type = models.CharField(max_length=10, choices=DocType.choices)
    document = models.FileField(
        upload_to=RandomFilename("verification"), storage=get_private_storage, validators=[validate_document]
    )
    official_email = models.EmailField(help_text="An email on the company's own domain")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True)
    reviewer_notes = models.TextField(blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="verifications_reviewed"
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["company"], condition=models.Q(status="pending"), name="one_pending_verification"
            )
        ]

    def __str__(self):
        return f"Verification for {self.company} ({self.status})"


RATING = [MinValueValidator(1), MaxValueValidator(5)]


class Review(UUIDModel):
    """An InternConnect review of a company, by a student who applied there (one per student per company)."""

    class Association(models.TextChoices):
        APPLIED = "applied", "Applied"
        INTERVIEWED = "interviewed", "Interviewed"
        SELECTED = "selected", "Selected / worked here"

    CATEGORIES = [
        ("work_environment", "Work environment"),
        ("internship_experience", "Internship / job experience"),
        ("mentorship", "Mentorship & guidance"),
        ("pay_transparency", "Stipend & salary transparency"),
        ("learning", "Learning opportunities"),
        ("recruitment", "Recruitment & interview experience"),
    ]

    company = models.ForeignKey(CompanyProfile, on_delete=models.CASCADE, related_name="reviews")
    student = models.ForeignKey("students.StudentProfile", on_delete=models.CASCADE, related_name="reviews")
    rating = models.PositiveSmallIntegerField(validators=RATING)
    work_environment = models.PositiveSmallIntegerField(null=True, blank=True, validators=RATING)
    internship_experience = models.PositiveSmallIntegerField(null=True, blank=True, validators=RATING)
    mentorship = models.PositiveSmallIntegerField(null=True, blank=True, validators=RATING)
    pay_transparency = models.PositiveSmallIntegerField(null=True, blank=True, validators=RATING)
    learning = models.PositiveSmallIntegerField(null=True, blank=True, validators=RATING)
    recruitment = models.PositiveSmallIntegerField(null=True, blank=True, validators=RATING)
    title = models.CharField(max_length=120)
    body = models.TextField(max_length=2000)
    association = models.CharField(max_length=12, choices=Association.choices, default=Association.APPLIED,
                                   help_text="How far the reviewer got with this company (from their applications)")
    is_visible = models.BooleanField(default=True, db_index=True)
    moderation_note = models.CharField(max_length=300, blank=True)
    helpful_count = models.PositiveIntegerField(default=0)
    edited_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["company", "student"], name="one_review_per_student_company"),
            models.CheckConstraint(condition=models.Q(rating__gte=1, rating__lte=5), name="rating_1_to_5"),
        ]

    def __str__(self):
        return f"{self.rating}★ {self.company}"


class ReviewResponse(UUIDModel):
    """The company's public reply to a review (one per review)."""

    review = models.OneToOneField(Review, on_delete=models.CASCADE, related_name="response")
    body = models.TextField(max_length=1500)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")


class ReviewVote(models.Model):
    review = models.ForeignKey(Review, on_delete=models.CASCADE, related_name="votes")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["review", "user"], name="one_helpful_vote")]


class ReviewReport(UUIDModel):
    class Reason(models.TextChoices):
        FAKE = "fake", "Fake or not a real experience"
        ABUSIVE = "abusive", "Abusive, hateful or harassing"
        PERSONAL = "personal", "Shares personal information"
        SPAM = "spam", "Spam or advertising"
        OFF_TOPIC = "off_topic", "Not about this company"
        OTHER = "other", "Something else"

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        UPHELD = "upheld", "Upheld (review hidden)"
        DISMISSED = "dismissed", "Dismissed"

    review = models.ForeignKey(Review, on_delete=models.CASCADE, related_name="reports")
    reporter = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="review_reports")
    reason = models.CharField(max_length=12, choices=Reason.choices)
    details = models.TextField(max_length=1000, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.OPEN, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["review", "reporter"], name="one_report_per_user_review")]


class CompanyPhoto(UUIDModel):
    """Public office / workplace photos shown on the company page and map."""

    class Kind(models.TextChoices):
        OFFICE = "office", "Office"
        WORKPLACE = "workplace", "Workplace"
        TEAM = "team", "Team"
        EVENT = "event", "Event"

    company = models.ForeignKey(CompanyProfile, on_delete=models.CASCADE, related_name="photos")
    image = models.ImageField(upload_to=RandomFilename("companies/photos"))
    caption = models.CharField(max_length=140, blank=True)
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.OFFICE)
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["order", "created_at"]


class CompanyBranch(UUIDModel):
    """An additional office of a company (the headquarters lives on CompanyProfile).

    Listings can be tied to a branch so students see - and get directions to - the right office.
    """

    company = models.ForeignKey(CompanyProfile, on_delete=models.CASCADE, related_name="branches")
    name = models.CharField(max_length=100, help_text="e.g. Whitefield office")
    address = models.CharField(max_length=255)
    city = models.ForeignKey("core.City", on_delete=models.PROTECT, related_name="company_branches")
    latitude = models.DecimalField(max_digits=9, decimal_places=6)
    longitude = models.DecimalField(max_digits=9, decimal_places=6)

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["company", "name"], name="uniq_branch_name_per_company")]

    def __str__(self):
        return f"{self.company.name} - {self.name}"


class CompanyPlace(UUIDModel):
    """A real office imported from OpenStreetMap that hasn't joined InternConnect.

    Shown on the map as "Not on InternConnect yet" with no internships, ratings or reviews.
    A company account can claim it; once an admin approves, the listing is hidden and the
    company's own profile (with its real listings and reviews) takes its place.
    Data © OpenStreetMap contributors, ODbL.
    """

    osm_type = models.CharField(max_length=8)  # node / way / relation
    osm_id = models.BigIntegerField()
    name = models.CharField(max_length=200, db_index=True)
    kind = models.CharField(max_length=60, blank=True, help_text="OSM tag value, e.g. it, lawyer, hospital")
    category = models.ForeignKey("internships.Category", on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name="places")
    city = models.ForeignKey("core.City", on_delete=models.SET_NULL, null=True, blank=True, related_name="places")
    address = models.CharField(max_length=255, blank=True)
    website = models.URLField(blank=True)
    latitude = models.DecimalField(max_digits=9, decimal_places=6)
    longitude = models.DecimalField(max_digits=9, decimal_places=6)
    claimed_by = models.ForeignKey(CompanyProfile, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="claimed_places")
    is_hidden = models.BooleanField(default=False, help_text="Hide from the map (closed, wrong, or claimed).")

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["osm_type", "osm_id"], name="uniq_osm_object")]
        indexes = [models.Index(fields=["latitude", "longitude"])]

    def __str__(self):
        return self.name


class PlaceClaim(UUIDModel):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending review"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    place = models.ForeignKey(CompanyPlace, on_delete=models.CASCADE, related_name="claims")
    company = models.ForeignKey(CompanyProfile, on_delete=models.CASCADE, related_name="place_claims")
    message = models.TextField(max_length=1000, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True)
    reviewer_notes = models.TextField(blank=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name="+")
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["place", "company"], condition=models.Q(status="pending"),
                                               name="one_pending_claim_per_company_place")]


class ReviewPhoto(models.Model):
    """Workplace photo attached to a review by its author (re-encoded, EXIF stripped)."""

    MAX_PER_REVIEW = 4

    review = models.ForeignKey(Review, on_delete=models.CASCADE, related_name="photos")
    image = models.ImageField(upload_to=RandomFilename("reviews/photos"), validators=[validate_image])
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]


class MapContribution(UUIDModel):
    """A suggestion from any signed-in user to improve the map; applied only after an admin approves it."""

    class Kind(models.TextChoices):
        MISSING_COMPANY = "missing_company", "Missing company or office"
        LOCATION = "location", "Wrong location"
        BRANCH = "branch", "New branch / office"
        INCORRECT = "incorrect", "Incorrect or outdated information"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    contributor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="map_contributions")
    kind = models.CharField(max_length=16, choices=Kind.choices)
    company = models.ForeignKey(CompanyProfile, on_delete=models.CASCADE, null=True, blank=True, related_name="contributions")
    place = models.ForeignKey("CompanyPlace", on_delete=models.CASCADE, null=True, blank=True, related_name="contributions")
    name = models.CharField(max_length=200, blank=True, help_text="Company or office name (missing company / branch)")
    address = models.CharField(max_length=255, blank=True)
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    website = models.URLField(blank=True)
    details = models.TextField(max_length=1000, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True)
    reviewer_notes = models.CharField(max_length=1000, blank=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.get_kind_display()}: {self.name or self.company or self.place}"
