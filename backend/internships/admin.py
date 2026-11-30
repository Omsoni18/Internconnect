from django.contrib import admin

from .models import Category, Internship, SavedInternship, Skill


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ["name", "slug", "order", "is_active"]
    prepopulated_fields = {"slug": ["name"]}


@admin.register(Skill)
class SkillAdmin(admin.ModelAdmin):
    search_fields = ["name"]
    prepopulated_fields = {"slug": ["name"]}


@admin.register(Internship)
class InternshipAdmin(admin.ModelAdmin):
    list_display = ["title", "company", "category", "status", "moderation", "deadline", "published_at"]
    list_filter = ["status", "moderation", "work_mode", "category"]
    search_fields = ["title", "company__name"]
    raw_id_fields = ["company", "city"]
    filter_horizontal = ["skills"]

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        form.instance.refresh_search_vector()


admin.site.register(SavedInternship)
