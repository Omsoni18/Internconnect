from django.contrib import admin

from .models import Application, ApplicationStatusHistory


class HistoryInline(admin.TabularInline):
    model = ApplicationStatusHistory
    extra = 0
    readonly_fields = ["from_status", "to_status", "changed_by", "note", "created_at"]


@admin.register(Application)
class ApplicationAdmin(admin.ModelAdmin):
    list_display = ["student", "internship", "status", "created_at"]
    list_filter = ["status"]
    raw_id_fields = ["student", "internship", "resume"]
    inlines = [HistoryInline]
