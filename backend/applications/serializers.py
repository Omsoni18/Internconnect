from rest_framework import serializers

from core.media import media_url

from .models import Application, ApplicationStatusHistory


class InternshipRefSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    kind = serializers.CharField()
    title = serializers.CharField()
    slug = serializers.CharField()
    location = serializers.CharField(source="location_display")
    stipend = serializers.CharField(source="stipend_display")
    category_slug = serializers.CharField(source="category.slug")
    company_name = serializers.CharField(source="company.name")
    company_slug = serializers.CharField(source="company.slug")
    company_logo = serializers.SerializerMethodField()

    def get_company_logo(self, obj):
        return media_url(obj.company.logo)


class HistorySerializer(serializers.ModelSerializer):
    to_label = serializers.CharField(source="get_to_status_display")
    changed_by = serializers.SerializerMethodField()

    class Meta:
        model = ApplicationStatusHistory
        fields = ["from_status", "to_status", "to_label", "note", "created_at", "changed_by"]

    def get_changed_by(self, obj):
        return obj.changed_by.get_short_name() if obj.changed_by else None


class StudentApplicationSerializer(serializers.ModelSerializer):
    internship = InternshipRefSerializer(read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    resume_title = serializers.CharField(source="resume.title", read_only=True)
    branch_name = serializers.CharField(source="branch.name", read_only=True, default=None)
    is_active = serializers.BooleanField(read_only=True)
    pipeline_index = serializers.IntegerField(read_only=True)

    class Meta:
        model = Application
        fields = ["id", "internship", "status", "status_label", "is_active", "pipeline_index", "resume",
                  "resume_title", "cover_letter", "availability", "created_at", "status_changed_at",
                  "branch_name", "answers"]


class ApplySerializer(serializers.Serializer):
    internship = serializers.UUIDField()
    resume = serializers.UUIDField()
    cover_letter = serializers.CharField(max_length=3000, required=False, allow_blank=True)
    availability = serializers.CharField(max_length=200, required=False, allow_blank=True)
    branch = serializers.UUIDField(required=False, allow_null=True)
    answers = serializers.ListField(child=serializers.CharField(max_length=1500, allow_blank=True), max_length=5,
                                    required=False)


class CompanyApplicationSerializer(serializers.ModelSerializer):
    internship = InternshipRefSerializer(read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    student_name = serializers.CharField(source="student.user.get_full_name", read_only=True)
    student_headline = serializers.CharField(source="student.headline", read_only=True)
    student_city = serializers.SerializerMethodField()
    allowed_statuses = serializers.SerializerMethodField()
    resume_content_type = serializers.CharField(source="resume.content_type", read_only=True)
    branch_name = serializers.CharField(source="branch.name", read_only=True, default=None)

    class Meta:
        model = Application
        fields = ["id", "internship", "status", "status_label", "student_name", "student_headline", "student_city",
                  "resume", "resume_content_type", "allowed_statuses", "created_at", "status_changed_at",
                  "branch_name", "answers"]

    def get_student_city(self, obj):
        return obj.student.city.name if obj.student.city_id else None

    def get_allowed_statuses(self, obj):
        allowed = obj.COMPANY_TRANSITIONS.get(obj.status, set())
        return [{"value": s.value, "label": s.label} for s in Application.Status
                if s in allowed and s != Application.Status.INTERVIEW]


class StatusChangeSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=Application.Status.choices)
    note = serializers.CharField(max_length=500, required=False, allow_blank=True)


class MessageSerializer(serializers.Serializer):
    subject = serializers.CharField(max_length=120)
    message = serializers.CharField(max_length=2000)
