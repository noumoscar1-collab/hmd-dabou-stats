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

# En R2/S3, MEDIA_URL est une URL absolue : ne pas monter de route locale.
if settings.DEBUG and not getattr(settings, "STOCKAGE_R2_ACTIF", False):
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
