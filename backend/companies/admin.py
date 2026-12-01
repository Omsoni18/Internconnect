from django.contrib import admin

from .models import CompanyPlace, CompanyProfile, CompanyVerification, PlaceClaim, Review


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


@admin.register(CompanyPlace)
class CompanyPlaceAdmin(admin.ModelAdmin):
    list_display = ["name", "kind", "category", "city", "claimed_by", "is_hidden"]
    list_filter = ["is_hidden", "category", "kind"]
    search_fields = ["name", "address"]
    raw_id_fields = ["city", "claimed_by"]
    readonly_fields = ["osm_type", "osm_id"]


@admin.register(PlaceClaim)
class PlaceClaimAdmin(admin.ModelAdmin):
    list_display = ["place", "company", "status", "created_at"]
    list_filter = ["status"]
    raw_id_fields = ["place", "company", "reviewed_by"]
