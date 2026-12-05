"""Installable app for phones and laptops (milestone 14b): manifest, service
worker, offline page. The service worker caches only static files and the
offline page; signed-in pages are never stored on the device."""

import hashlib

from django.conf import settings
from django.http import JsonResponse
from django.shortcuts import render
from django.templatetags.static import static
from django.views.decorators.cache import cache_control
from django.views.decorators.http import require_GET

THEME = "#0b1220"


@require_GET
@cache_control(max_age=3600)
def manifest(request):
    data = {
        "name": settings.HOUSEHOLD_NAME,
        "short_name": "Family Hub",
        "description": "Parent tools for the family hub",
        "id": "/",
        "start_url": "/parent/",
        "scope": "/",
        "display": "standalone",
        "background_color": THEME,
        "theme_color": THEME,
        "icons": [
            {"src": static("icons/icon-192.png"), "sizes": "192x192", "type": "image/png"},
            {"src": static("icons/icon-512.png"), "sizes": "512x512", "type": "image/png"},
            {
                "src": static("icons/icon-maskable-512.png"),
                "sizes": "512x512",
                "type": "image/png",
                "purpose": "maskable",
            },
        ],
    }
    return JsonResponse(data, content_type="application/manifest+json")


@require_GET
@cache_control(no_cache=True)
def service_worker(request):
    assets = [
        static("css/kiosk.css"),
        static("css/remote.css"),
        static("icons/icon-192.png"),
        static("vendor/htmx-2.0.11.min.js"),
    ]
    response = render(
        request,
        "core/sw.js",
        {"assets": assets, "version": hashlib.sha256("|".join(assets).encode()).hexdigest()[:12]},
        content_type="text/javascript",
    )
    response["Service-Worker-Allowed"] = "/"
    return response


@require_GET
def offline(request):
    return render(request, "core/offline.html", {"household_name": settings.HOUSEHOLD_NAME})
