"""Routing principal."""
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

from gestion import views as gestion_views

urlpatterns = [
    path("health", gestion_views.health, name="health"),  # contrôle de santé Render
    path("admin/", admin.site.urls),
    path("", include("gestion.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
