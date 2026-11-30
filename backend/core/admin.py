from django.contrib import admin

from .models import AuditLog, City, Report


@admin.register(City)
class CityAdmin(admin.ModelAdmin):
    list_display = ["name", "state", "latitude", "longitude"]
    list_filter = ["state"]
    search_fields = ["name", "state"]


@admin.register(Report)
class ReportAdmin(admin.ModelAdmin):
    list_display = ["target_type", "reason", "status", "reporter", "created_at"]
    list_filter = ["status", "target_type", "reason"]
    raw_id_fields = ["reporter", "company", "internship", "resolved_by"]


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ["created_at", "action", "actor", "target_repr", "ip_address"]
    list_filter = ["action"]
    search_fields = ["action", "target_repr", "actor__email"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
