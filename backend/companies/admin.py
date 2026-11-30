from django.contrib import admin

from .models import CompanyProfile, CompanyVerification, Review


@admin.register(CompanyProfile)
class CompanyProfileAdmin(admin.ModelAdmin):
    list_display = ["name", "user", "is_verified", "is_suspended", "city", "created_at"]
    list_filter = ["is_verified", "is_suspended"]
    search_fields = ["name", "user__email"]
    raw_id_fields = ["user", "city"]


@admin.register(CompanyVerification)
class CompanyVerificationAdmin(admin.ModelAdmin):
    list_display = ["company", "legal_name", "document_type", "status", "created_at"]
    list_filter = ["status"]
    exclude = ["document"]


@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    list_display = ["company", "student", "rating", "is_visible", "created_at"]
    list_filter = ["is_visible", "rating"]
