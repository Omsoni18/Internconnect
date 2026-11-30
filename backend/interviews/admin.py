from django.contrib import admin

from .models import Interview


@admin.register(Interview)
class InterviewAdmin(admin.ModelAdmin):
    list_display = ["application", "round_name", "scheduled_at", "mode", "status", "student_response"]
    list_filter = ["status", "mode"]
    raw_id_fields = ["application", "created_by"]
