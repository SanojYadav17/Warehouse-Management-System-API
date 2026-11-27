"""URL configuration for wms_project."""

from django.contrib import admin
from django.urls import include, path
from warehouse.views import health_check

urlpatterns = [
    path("admin/", admin.site.urls),
    path("health/", health_check, name="health"),
    path("api/", include("warehouse.urls")),
]
