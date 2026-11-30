import copy

from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils import timezone
from rest_framework import serializers

from core.media import media_url
from core.models import City

from .models import Category, Internship, Skill


class CitySerializer(serializers.ModelSerializer):
    class Meta:
        model = City
        fields = ["id", "name", "state", "latitude", "longitude"]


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

    class Meta:
        model = Internship
        fields = ["id", "slug", "title", "company", "category", "city", "location", "work_mode", "internship_type",
                  "is_paid", "stipend_min", "stipend_max", "stipend", "duration_months", "experience", "deadline",
                  "days_left", "published_at", "distance_km"]

    def get_distance_km(self, obj):
        d = getattr(obj, "distance_km", None)
        return round(d, 1) if d is not None else None


class InternshipDetailSerializer(InternshipCardSerializer):
    skills = SkillNamesField(read_only=True)
    perks_list = serializers.ListField(read_only=True)
    is_live = serializers.BooleanField(read_only=True)

    class Meta(InternshipCardSerializer.Meta):
        fields = InternshipCardSerializer.Meta.fields + [
            "description", "responsibilities", "requirements", "perks", "perks_list", "skills", "address",
            "openings", "qualification", "start_date", "status", "moderation", "moderation_note", "views_count",
            "is_live", "created_at",
        ]


class InternshipWriteSerializer(serializers.ModelSerializer):
    """Company create/update. Model.clean() rules are enforced."""

    category = serializers.PrimaryKeyRelatedField(queryset=Category.objects.filter(is_active=True))
    city = serializers.PrimaryKeyRelatedField(queryset=City.objects.all(), allow_null=True, required=False)
    skills = SkillNamesField()

    class Meta:
        model = Internship
        fields = ["title", "category", "description", "responsibilities", "requirements", "perks", "skills",
                  "work_mode", "city", "address", "internship_type", "is_paid", "stipend_min", "stipend_max",
                  "duration_months", "openings", "qualification", "experience", "start_date", "deadline"]

    def validate_deadline(self, value):
        if value < timezone.localdate() and (self.instance is None or value != self.instance.deadline):
            raise serializers.ValidationError("Deadline cannot be in the past.")
        return value

    def validate(self, attrs):
        data = {k: v for k, v in attrs.items() if k != "skills"}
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
        if not obj.is_paid:
            attrs["stipend_min"] = attrs["stipend_max"] = 0
        return attrs

    def _skills(self, obj, names):
        if names is not None:
            obj.skills.set(Skill.from_names(names))
        obj.refresh_search_vector()

    def create(self, validated):
        names = validated.pop("skills", [])
        obj = Internship.objects.create(**validated)
        self._skills(obj, names)
        return obj

    def update(self, instance, validated):
        names = validated.pop("skills", None)
        obj = super().update(instance, validated)
        self._skills(obj, names)
        return obj


class ManageInternshipSerializer(InternshipDetailSerializer):
    n_apps = serializers.IntegerField(read_only=True)
    n_new = serializers.IntegerField(read_only=True)
    category_id = serializers.IntegerField(read_only=True)
    city_id = serializers.IntegerField(read_only=True, allow_null=True)

    class Meta(InternshipDetailSerializer.Meta):
        fields = InternshipDetailSerializer.Meta.fields + ["n_apps", "n_new", "category_id", "city_id", "closed_at"]
