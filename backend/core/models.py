import uuid

from django.conf import settings
from django.contrib.postgres.indexes import OpClass
from django.db import models
from django.db.models.functions import Upper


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
    """Every Indian city, town and village with its district, state and coordinates.

    The original ~200 reference cities are ``is_major`` (shown in short lists, used for the
    OpenStreetMap office import). The rest come from the GeoNames gazetteer
    (``import_india_places``, CC BY 4.0) and are found with the type-to-search place API.
    """

    class Kind(models.TextChoices):
        CITY = "city", "City"
        TOWN = "town", "Town"
        VILLAGE = "village", "Village"
        LOCALITY = "locality", "Locality"

    name = models.CharField(max_length=100)
    district = models.CharField(max_length=100, blank=True)
    state = models.CharField(max_length=100)
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.CITY)
    population = models.PositiveIntegerField(null=True, blank=True)
    is_major = models.BooleanField(default=False)
    geonames_id = models.PositiveIntegerField(null=True, blank=True, unique=True)
    latitude = models.DecimalField(max_digits=9, decimal_places=6)
    longitude = models.DecimalField(max_digits=9, decimal_places=6)
    osm_imported_at = models.DateTimeField(null=True, blank=True, editable=False,
                                           help_text="Last successful OpenStreetMap office import for this city")

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "cities"
        constraints = [models.UniqueConstraint(fields=["name", "state"], condition=models.Q(geonames_id__isnull=True),
                                               name="uniq_city_state")]
        indexes = [
            # Type-to-search: UPPER(name) LIKE 'DABH%' uses this index.
            models.Index(OpClass(Upper("name"), name="text_pattern_ops"), name="city_name_prefix"),
            models.Index(fields=["state", "district"], name="city_state_district"),
            # Only ~200 major cities: a small partial index serves the short lists.
            models.Index(fields=["name"], condition=models.Q(is_major=True), name="city_major"),
        ]

    def __str__(self):
        if self.district and not self.is_major and self.district.lower() != self.name.lower():
            return f"{self.name}, {self.district}, {self.state}"
        return f"{self.name}, {self.state}"


class DataImport(models.Model):
    """Records that a one-off reference data import finished (so boot-time imports become no-ops)."""

    key = models.CharField(max_length=50, unique=True)
    finished_at = models.DateTimeField(auto_now=True)
    note = models.CharField(max_length=255, blank=True)

    def __str__(self):
        return self.key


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


class Amenity(models.Model):
    """Useful places for students near offices: colleges, coworking spaces, libraries, hostels and
    stations. Imported from the OpenStreetMap India extract (``import_amenities``); data
    © OpenStreetMap contributors, ODbL."""

    class Kind(models.TextChoices):
        COLLEGE = "college", "College / university"
        COWORKING = "coworking", "Coworking space"
        LIBRARY = "library", "Library"
        HOSTEL = "hostel", "Hostel / student housing"
        STATION = "station", "Station"

    osm_type = models.CharField(max_length=8)
    osm_id = models.BigIntegerField()
    kind = models.CharField(max_length=12, choices=Kind.choices, db_index=True)
    name = models.CharField(max_length=200)
    address = models.CharField(max_length=255, blank=True)
    website = models.URLField(blank=True)
    latitude = models.DecimalField(max_digits=9, decimal_places=6)
    longitude = models.DecimalField(max_digits=9, decimal_places=6)

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["osm_type", "osm_id"], name="uniq_amenity_osm_object")]

    def __str__(self):
        return f"{self.name} ({self.get_kind_display()})"


class AdminArea(models.Model):
    """An administrative area with its real border: state, district, sub-district (taluka / tehsil),
    city or municipal limit, or ward. Built from OpenStreetMap (ODbL) by the monthly OSM job and,
    for some city limits, DataMeet's municipal data (CC BY 4.0); see ``import_admin_areas``.

    The border lives in a PostGIS ``geom`` column (added by the migration, not a Django field) so
    "which companies are inside this district" is one indexed ST_Contains query; ``geojson`` holds
    the same simplified outline for drawing on the map. Only published borders are stored: places
    without one simply have no row (the map says so instead of drawing a guess).
    """

    class Level(models.TextChoices):
        STATE = "state", "State / Union Territory"
        DISTRICT = "district", "District"
        SUBDISTRICT = "subdistrict", "Taluka / Tehsil"
        MUNICIPALITY = "municipality", "City / municipal limit"
        WARD = "ward", "Ward"

    key = models.CharField(max_length=40, unique=True, help_text="Source id, e.g. relation:1949080")
    level = models.CharField(max_length=14, choices=Level.choices, db_index=True)
    name = models.CharField(max_length=150)
    name_local = models.CharField(max_length=150, blank=True)
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="children")
    state = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    district = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    lgd_code = models.CharField("Local Government Directory code", max_length=20, blank=True)
    wikidata = models.CharField(max_length=20, blank=True)
    west = models.FloatField()
    south = models.FloatField()
    east = models.FloatField()
    north = models.FloatField()
    area_km2 = models.FloatField(null=True, blank=True)
    geojson = models.TextField(help_text="Simplified outline (GeoJSON geometry) for drawing")
    source = models.CharField(max_length=160)
    license = models.CharField(max_length=40)
    verification = models.CharField(max_length=20, help_text="community (OpenStreetMap) or municipal (official ward maps)")
    dataset_version = models.CharField(max_length=20)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["level", "name"]
        indexes = [models.Index(fields=["level", "west", "south", "east", "north"], name="adminarea_level_bbox")]

    def __str__(self):
        return f"{self.name} ({self.get_level_display()})"
