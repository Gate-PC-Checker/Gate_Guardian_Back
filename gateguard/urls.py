from django.contrib import admin
from django.http import HttpResponse
from django.urls import include, path, re_path
from django.conf import settings
from django.views.generic import TemplateView
from django.views.static import serve


def serve_media(request, path):
    """Serve media from persistent DB storage first, falling back to local MEDIA_ROOT."""
    normalized = (path or "").lstrip("/")
    try:
        from accounts.models import StoredMediaFile
        obj = StoredMediaFile.objects.filter(name=normalized).first()
        if obj is not None:
            response = HttpResponse(bytes(obj.content), content_type=obj.content_type or "application/octet-stream")
            response["Cache-Control"] = "public, max-age=86400"
            return response
    except Exception:
        pass
    return serve(request, normalized, document_root=settings.MEDIA_ROOT)


urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/auth/", include("accounts.urls")),
    path("api/dpts/", include("dpts.urls")),
    path("api/devices/", include("devices.urls")),
    path("api/scans/", include("scans.urls")),
    path("api/guests/", include("guests.urls")),
    path("guard-scanner/", TemplateView.as_view(template_name="guard_scanner.html"), name="guard-scanner"),
]

if settings.DEBUG:
    urlpatterns += [path(settings.STATIC_URL.lstrip("/"), serve, {"document_root": settings.STATIC_ROOT})]

urlpatterns += [re_path(r"^media/(?P<path>.*)$", serve_media)]
