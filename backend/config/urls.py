from django.conf import settings
from django.contrib import admin
from django.http import JsonResponse
from django.urls import include, path, re_path
from django.views.static import serve

admin.site.site_header = "InternConnect database admin"
admin.site.site_title = "InternConnect admin"


def root(request):
    return JsonResponse({"service": "InternConnect API", "api": "/api/v1/", "health": "/api/v1/health/"})


urlpatterns = [
    path("", root),
    path("django-admin/", admin.site.urls),
    path("api/v1/", include("config.api_urls")),
]

if settings.SERVE_MEDIA:
    # Public uploads (logos, photos) when not using S3. Private files are never served here.
    urlpatterns += [re_path(r"^media/(?P<path>.*)$", serve, {"document_root": settings.MEDIA_ROOT})]
