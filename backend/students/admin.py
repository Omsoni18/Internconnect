from django.contrib import admin

from .models import Certification, Education, Experience, Project, Resume, StudentProfile


class EducationInline(admin.TabularInline):
    model = Education
    extra = 0


class ResumeInline(admin.TabularInline):
    model = Resume
    extra = 0
    fields = ["title", "original_filename", "size", "is_default"]
    readonly_fields = fields


@admin.register(StudentProfile)
class StudentProfileAdmin(admin.ModelAdmin):
    list_display = ["user", "city", "created_at"]
    search_fields = ["user__email", "user__full_name"]
    raw_id_fields = ["user", "city", "preferred_city"]
    inlines = [EducationInline, ResumeInline]


admin.site.register([Certification, Project, Experience])
