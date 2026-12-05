from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from hub.kiosk.access import kiosk_device_required
from hub.themes import resolver


@require_GET
@never_cache
@kiosk_device_required
def theme_state(request):
    """Which theme this screen should be showing now. `theme.js` polls it."""
    return JsonResponse({"theme": resolver.for_request(request).theme.slug})
