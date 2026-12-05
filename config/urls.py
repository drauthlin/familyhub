from django.contrib import admin
from django.urls import include, path

from hub.core import pwa
from hub.core.views import healthz

urlpatterns = [
    path("healthz", healthz, name="healthz"),
    path("manifest.webmanifest", pwa.manifest, name="manifest"),
    path("sw.js", pwa.service_worker, name="service_worker"),
    path("offline", pwa.offline, name="offline"),
    path("admin/", admin.site.urls),
    path("account/", include("hub.accounts.urls")),
    path("account/passkey/", include(("hub.accounts.passkeys", "otp_webauthn"))),
    path("lists/", include("hub.lists.urls")),
    path("chores/", include("hub.chores.urls")),
    path("parent/", include("hub.parents.urls")),
    path("live/", include("hub.live.urls")),
    path("", include("hub.kiosk.urls")),
]
