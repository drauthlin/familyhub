from functools import wraps

from django.http import HttpResponseForbidden
from django.shortcuts import redirect

from hub.kiosk.access import current_profile, kiosk_device_required


def parent_required(view):
    """Parent tools need an open parent view (after a parent PIN) on a trusted screen."""

    @kiosk_device_required
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        profile = current_profile(request)
        if profile is None:
            return redirect("kiosk:family")
        if profile.is_kid:
            return HttpResponseForbidden("Parent tools need a parent PIN")
        request.parent = profile
        return view(request, *args, **kwargs)

    return wrapper


def can_set_pin(parent, target) -> bool:
    """Parents set kids' PINs and their own; only the admin parent sets another parent's."""
    return target.is_kid or target.pk == parent.pk or parent.is_admin
