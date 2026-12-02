import copy

from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils import timezone
from rest_framework import serializers

from core.media import media_url
from core.models import City

from companies.models import CompanyBranch

from .models import Category, Internship, Skill


class CitySerializer(serializers.ModelSerializer):
    class Meta:
        model = City
        fields = ["id", "name", "district", "state", "kind", "latitude", "longitude"]


class CategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ["id", "name", "slug", "icon", "description", "order", "is_active"]
        read_only_fields = ["slug"]


class CompanyMiniSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    name = serializers.CharField()
    slug = serializers.CharField()
    is_verified = serializers.BooleanField()
    logo = serializers.SerializerMethodField()

    def get_logo(self, obj):
        return media_url(obj.logo)


class SkillNamesField(serializers.ListField):
    child = serializers.CharField(max_length=80)

    def __init__(self, **kwargs):
        kwargs.setdefault("max_length", 20)
        kwargs.setdefault("required", False)
        super().__init__(**kwargs)

    def to_representation(self, value):
        return [s.name for s in value.all()]


class InternshipCardSerializer(serializers.ModelSerializer):
    """Compact representation for lists/cards."""

    company = CompanyMiniSerializer(read_only=True)
    category = CategorySerializer(read_only=True)
    city = CitySerializer(read_only=True)
    location = serializers.CharField(source="location_display", read_only=True)
    stipend = serializers.CharField(source="stipend_display", read_only=True)
    days_left = serializers.IntegerField(read_only=True)
    distance_km = serializers.SerializerMethodField()
    branch_name = serializers.CharField(source="branch.name", read_only=True, default=None)
    kind_label = serializers.CharField(source="get_kind_display", read_only=True)
    type_label = serializers.CharField(source="get_internship_type_display", read_only=True)

    class Meta:
        model = Internship
        fields = ["id", "kind", "kind_label", "type_label", "salary_min", "salary_max", "branch_name", "slug", "title", "company", "category", "city", "branch", "location", "work_mode", "internship_type",
                  "is_paid", "stipend_min", "stipend_max", "stipend", "duration_months", "experience", "deadline",
                  "days_left", "published_at", "distance_km", "department", "openings", "qualification"]

    def get_distance_km(self, obj):
        d = getattr(obj, "distance_km", None)
        return round(d, 1) if d is not None else None


def office_json(b):
    return {"id": str(b.id), "name": b.name, "address": b.address, "city_name": str(b.city),
            "location": {"lat": float(b.latitude), "lng": float(b.longitude), "precise": True}}


class InternshipDetailSerializer(InternshipCardSerializer):
    skills = SkillNamesField(read_only=True)
    perks_list = serializers.ListField(read_only=True)
    is_live = serializers.BooleanField(read_only=True)
    offices = serializers.SerializerMethodField()
    location_ids = serializers.SerializerMethodField()
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    experience_label = serializers.CharField(source="get_experience_display", read_only=True)
    qualification_label = serializers.CharField(source="get_qualification_display", read_only=True)

    class Meta(InternshipCardSerializer.Meta):
        fields = InternshipCardSerializer.Meta.fields + [
            "description", "responsibilities", "requirements", "perks", "perks_list", "skills", "address",
            "start_date", "status", "status_label", "moderation", "moderation_note", "views_count",
            "is_live", "created_at", "learning_outcomes", "working_hours", "questions", "show_recruiter",
            "offices", "location_ids", "experience_label", "qualification_label",
        ]

    def get_offices(self, obj):
        """Every office this role can be based at (applicants choose when there are several)."""
        return [office_json(b) for b in obj.office_choices()]

    def get_location_ids(self, obj):
        return [str(pk) for pk in obj.locations.values_list("pk", flat=True)]


class InternshipWriteSerializer(serializers.ModelSerializer):
    """Company create/update. Model.clean() rules are enforced."""

    category = serializers.PrimaryKeyRelatedField(queryset=Category.objects.filter(is_active=True))
    city = serializers.PrimaryKeyRelatedField(queryset=City.objects.all(), allow_null=True, required=False)
    branch = serializers.PrimaryKeyRelatedField(queryset=CompanyBranch.objects.all(), allow_null=True, required=False)
    locations = serializers.PrimaryKeyRelatedField(queryset=CompanyBranch.objects.all(), many=True, required=False)
    skills = SkillNamesField()
    questions = serializers.ListField(child=serializers.CharField(max_length=300, allow_blank=True), max_length=5,
                                      required=False)

    class Meta:
        model = Internship
        fields = ["kind", "branch", "locations", "salary_min", "salary_max", "title", "department", "category", "description",
                  "responsibilities", "requirements", "perks", "learning_outcomes", "working_hours", "questions",
                  "show_recruiter", "skills",
                  "work_mode", "city", "address", "internship_type", "is_paid", "stipend_min", "stipend_max",
                  "duration_months", "openings", "qualification", "experience", "start_date", "deadline"]

    def validate_locations(self, value):
        company = self.context.get("company")
        if any(company is None or b.company_id != company.pk for b in value):
            raise serializers.ValidationError("Choose your own offices.")
        return value

    def validate_deadline(self, value):
        if value < timezone.localdate() and (self.instance is None or value != self.instance.deadline):
            raise serializers.ValidationError("Deadline cannot be in the past.")
        return value

    def validate_branch(self, value):
        company = self.context.get("company")
        if value is not None and (company is None or value.company_id != company.pk):
            raise serializers.ValidationError("Choose one of your own offices.")
        return value

    def validate(self, attrs):
        if self.instance is not None and "kind" in attrs and attrs["kind"] != self.instance.kind:
            raise serializers.ValidationError({"kind": "An internship can't be turned into a job (or back). Create a new listing."})
        branch = attrs.get("branch", getattr(self.instance, "branch", None))
        if branch is not None and attrs.get("work_mode", getattr(self.instance, "work_mode", None)) != Internship.WorkMode.REMOTE:
            attrs["city"] = branch.city  # the office decides the city
            if not attrs.get("address"):
                attrs["address"] = branch.address
        if attrs.get("work_mode") == Internship.WorkMode.REMOTE:
            attrs["locations"] = []  # remote roles have no office to choose
        data = {k: v for k, v in attrs.items() if k not in ("skills", "locations")}
        obj = copy.copy(self.instance) if self.instance is not None else Internship()
        for k, v in data.items():
            setattr(obj, k, v)
        if obj.work_mode == Internship.WorkMode.REMOTE:
            attrs["city"] = None
            obj.city = None
        try:
            obj.clean()
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.message_dict)
        # clean() normalises pay fields per kind; copy them back.
        for f in ("is_paid", "stipend_min", "stipend_max", "salary_min", "salary_max", "duration_months", "questions"):
            attrs[f] = getattr(obj, f)
        if not obj.is_paid:
            attrs["stipend_min"] = attrs["stipend_max"] = 0
        return attrs

    def _skills(self, obj, names):
        if names is not None:
            obj.skills.set(Skill.from_names(names))
        obj.refresh_search_vector()

    def create(self, validated):
        names = validated.pop("skills", [])
        locations = validated.pop("locations", [])
        obj = Internship.objects.create(**validated)
        obj.locations.set(locations)
        self._skills(obj, names)
        return obj

    def update(self, instance, validated):
        names = validated.pop("skills", None)
        locations = validated.pop("locations", None)
        obj = super().update(instance, validated)
        if locations is not None:
            obj.locations.set(locations)
        self._skills(obj, names)
        return obj


class ManageInternshipSerializer(InternshipDetailSerializer):
    n_apps = serializers.IntegerField(read_only=True)
    n_new = serializers.IntegerField(read_only=True)
    category_id = serializers.IntegerField(read_only=True)
    city_id = serializers.IntegerField(read_only=True, allow_null=True)

    class Meta(InternshipDetailSerializer.Meta):
        fields = InternshipDetailSerializer.Meta.fields + ["n_apps", "n_new", "category_id", "city_id", "branch_id",
                                                           "closed_at"]
