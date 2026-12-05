from django.utils import timezone
from rest_framework import serializers

from core.media import media_url
from core.models import City
from internships.models import Category
from internships.serializers import SkillNamesField

from .models import Certification, Education, Experience, Project, Resume, StudentProfile


class EducationSerializer(serializers.ModelSerializer):
    level_label = serializers.CharField(source="get_level_display", read_only=True)

    class Meta:
        model = Education
        fields = ["id", "level", "level_label", "institution", "degree", "field_of_study", "start_year", "end_year",
                  "grade", "is_current"]

    def validate(self, attrs):
        def value(name):
            return attrs[name] if name in attrs else getattr(self.instance, name, None)

        level = value("level")
        errors = {}
        if level in Education.SCHOOL_LEVELS:
            # 10th / 12th: only the year of passing; degree is optional.
            attrs["start_year"] = None
            attrs["is_current"] = False
            if not value("end_year"):
                errors["end_year"] = "Enter the year of passing."
        else:
            if not value("degree"):
                errors["degree"] = "Enter your degree, e.g. B.Com or B.Tech."
            if not value("start_year"):
                errors["start_year"] = "Enter the start year."
            s, e = value("start_year"), value("end_year")
            if s and e and e < s:
                errors["end_year"] = "End year must be after start year."
        if errors:
            raise serializers.ValidationError(errors)
        return attrs


class ExperienceSerializer(serializers.ModelSerializer):
    class Meta:
        model = Experience
        fields = ["id", "organisation", "role", "description", "start_date", "end_date", "is_current"]

    def validate(self, attrs):
        s = attrs.get("start_date", getattr(self.instance, "start_date", None))
        e = attrs.get("end_date", getattr(self.instance, "end_date", None))
        if s and e and e < s:
            raise serializers.ValidationError({"end_date": "End date must be after start date."})
        return attrs


class ProjectSerializer(serializers.ModelSerializer):
    class Meta:
        model = Project
        fields = ["id", "title", "description", "url", "start_date", "end_date"]


class CertificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Certification
        fields = ["id", "name", "issuer", "issued_on", "credential_url"]


class ResumeSerializer(serializers.ModelSerializer):
    file = serializers.FileField(write_only=True)

    class Meta:
        model = Resume
        fields = ["id", "title", "file", "original_filename", "content_type", "size", "is_default", "created_at"]
        read_only_fields = ["original_filename", "content_type", "size", "created_at"]


class StudentProfileSerializer(serializers.ModelSerializer):
    full_name = serializers.CharField(source="user.full_name", max_length=150)
    email = serializers.EmailField(source="user.email", read_only=True)
    phone = serializers.CharField(source="user.phone", read_only=True)
    photo = serializers.SerializerMethodField()
    skills = SkillNamesField()
    city = serializers.PrimaryKeyRelatedField(queryset=City.objects.all(), allow_null=True, required=False)
    preferred_city = serializers.PrimaryKeyRelatedField(queryset=City.objects.all(), allow_null=True, required=False)
    preferred_categories = serializers.PrimaryKeyRelatedField(
        queryset=Category.objects.filter(is_active=True), many=True, required=False)
    preferred_work_modes = serializers.ListField(
        child=serializers.ChoiceField(choices=["onsite", "hybrid", "remote"]), required=False, max_length=3)
    completion = serializers.IntegerField(read_only=True)
    city_name = serializers.SerializerMethodField()

    class Meta:
        model = StudentProfile
        fields = ["id", "full_name", "email", "phone", "photo", "headline", "bio", "date_of_birth", "gender", "city",
                  "city_name", "linkedin_url", "portfolio_url", "skills", "preferred_categories", "preferred_city",
                  "search_radius_km", "preferred_work_modes", "preferred_duration_months", "paid_preference",
                  "expected_stipend", "available_from", "completion",
                  "home_label", "home_lat", "home_lng", "college_label", "college_lat", "college_lng"]

    def validate(self, attrs):
        attrs = super().validate(attrs)
        for place in ("home", "college"):
            lat = attrs.get(f"{place}_lat", getattr(self.instance, f"{place}_lat", None))
            lng = attrs.get(f"{place}_lng", getattr(self.instance, f"{place}_lng", None))
            if (lat is None) != (lng is None):
                raise serializers.ValidationError({f"{place}_lat": "Pick the place on the map or from the list."})
            if lat is not None and not (6.0 <= float(lat) <= 37.6 and 68.0 <= float(lng) <= 97.5):
                raise serializers.ValidationError({f"{place}_lat": "Only places in India are supported."})
            if lat is None and f"{place}_lat" in attrs:
                attrs[f"{place}_label"] = ""  # cleared
        return attrs

    def get_photo(self, obj):
        return media_url(obj.photo)

    def get_city_name(self, obj):
        return str(obj.city) if obj.city else None

    def validate_date_of_birth(self, dob):
        if dob and (timezone.localdate().year - dob.year) < 14:
            raise serializers.ValidationError("You must be at least 14 years old.")
        return dob

    def update(self, instance, validated):
        from internships.models import Skill

        user_data = validated.pop("user", {})
        skills = validated.pop("skills", None)
        cats = validated.pop("preferred_categories", None)
        for k, v in validated.items():
            setattr(instance, k, v)
        instance.save()
        if "full_name" in user_data:
            instance.user.full_name = user_data["full_name"].strip()
            instance.user.save(update_fields=["full_name"])
        if skills is not None:
            instance.skills.set(Skill.from_names(skills))
        if cats is not None:
            instance.preferred_categories.set(cats)
        return instance


class StudentPublicSerializer(serializers.ModelSerializer):
    """What a company sees about an applicant."""

    full_name = serializers.CharField(source="user.full_name")
    email = serializers.EmailField(source="user.email")
    phone = serializers.CharField(source="user.phone")
    photo = serializers.SerializerMethodField()
    city = serializers.SerializerMethodField()
    skills = SkillNamesField(read_only=True)
    educations = EducationSerializer(many=True, read_only=True)
    experiences = ExperienceSerializer(many=True, read_only=True)
    projects = ProjectSerializer(many=True, read_only=True)
    certifications = CertificationSerializer(many=True, read_only=True)

    class Meta:
        model = StudentProfile
        fields = ["id", "full_name", "email", "phone", "photo", "headline", "bio", "city", "linkedin_url",
                  "portfolio_url", "skills", "educations", "experiences", "projects", "certifications",
                  "available_from"]

    def get_photo(self, obj):
        return media_url(obj.photo)

    def get_city(self, obj):
        return str(obj.city) if obj.city else None
