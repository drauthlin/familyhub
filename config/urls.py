from django.contrib import admin
from django.urls import include, path

from hub.core.views import healthz

urlpatterns = [
    path("healthz", healthz, name="healthz"),
    path("admin/", admin.site.urls),
    path("", include("hub.kiosk.urls")),
]
