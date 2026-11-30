from django.utils import timezone
from rest_framework import serializers

from .models import Interview


class InterviewSerializer(serializers.ModelSerializer):
    """Read representation shared by students and companies. `feedback` is company-only."""

    mode_label = serializers.CharField(source="get_mode_display", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    response_label = serializers.CharField(source="get_student_response_display", read_only=True)
    internship_title = serializers.CharField(source="application.internship.title", read_only=True)
    company_name = serializers.CharField(source="application.internship.company.name", read_only=True)
    student_name = serializers.CharField(source="application.student.user.get_full_name", read_only=True)
    application_id = serializers.UUIDField(source="application.id", read_only=True)
    is_upcoming = serializers.BooleanField(read_only=True)
    ends_at = serializers.DateTimeField(read_only=True)

    class Meta:
        model = Interview
        fields = ["id", "application_id", "internship_title", "company_name", "student_name", "round_name",
                  "scheduled_at", "ends_at", "duration_minutes", "mode", "mode_label", "meeting_link", "location",
                  "instructions", "status", "status_label", "student_response", "response_label", "student_note",
                  "feedback", "is_upcoming"]

    def to_representation(self, obj):
        data = super().to_representation(obj)
        if not self.context.get("company"):
            data.pop("feedback", None)
        return data


class InterviewWriteSerializer(serializers.ModelSerializer):
    class Meta:
        model = Interview
        fields = ["round_name", "scheduled_at", "duration_minutes", "mode", "meeting_link", "location",
                  "instructions"]

    def validate_scheduled_at(self, value):
        if value < timezone.now():
            raise serializers.ValidationError("Interview time must be in the future.")
        return value

    def validate(self, attrs):
        mode = attrs.get("mode", getattr(self.instance, "mode", Interview.Mode.VIDEO))
        link = attrs.get("meeting_link", getattr(self.instance, "meeting_link", ""))
        loc = attrs.get("location", getattr(self.instance, "location", ""))
        if mode == Interview.Mode.VIDEO and not link:
            raise serializers.ValidationError({"meeting_link": "Add the video meeting link."})
        if mode == Interview.Mode.IN_PERSON and not loc:
            raise serializers.ValidationError({"location": "Add the interview address."})
        return attrs


class RespondSerializer(serializers.Serializer):
    response = serializers.ChoiceField(choices=["accept", "reschedule", "decline"])
    note = serializers.CharField(max_length=500, required=False, allow_blank=True)

    def validate(self, attrs):
        if attrs["response"] == "reschedule" and not attrs.get("note"):
            raise serializers.ValidationError({"note": "Suggest a few times that work for you."})
        return attrs
