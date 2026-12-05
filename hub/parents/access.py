from functools import wraps
from urllib.parse import urlencode

from django.contrib.auth.views import redirect_to_login
from django.http import HttpResponseForbidden
from django.shortcuts import redirect
from django.urls import reverse

from hub.accounts import security
from hub.kiosk.access import DEVICE_COOKIE, current_profile, is_trusted_screen
from hub.kiosk.models import KioskDevice


def parent_required(view):
    """Parent tools open for either:

    - a parent signed in with a passkey or password + code (phones, laptops;
      ADR 0005), or
    - an open parent view after a parent PIN on an enrolled kiosk (ADR 0002).
    """

    @wraps(view)
    def wrapper(request, *args, **kwargs):
        user = request.user
        if user.is_authenticated:
            if not user.is_verified():
                return redirect("accounts:security")  # finish adding a sign-in method
            profile = security.parent_profile(user)
            if profile is None:
                return HttpResponseForbidden("Parent tools are for parents")
            request.parent = profile
            request.parent_remote = True
            return view(request, *args, **kwargs)

        if not is_trusted_screen(request):
            return redirect_to_login(request.get_full_path(), reverse("accounts:login"))
        profile = current_profile(request)
        if profile is None:
            if KioskDevice.from_token(request.COOKIES.get(DEVICE_COOKIE)) is not None:
                return redirect("kiosk:family")  # the kiosk: pick a parent and enter a PIN
            return redirect_to_login(request.get_full_path(), reverse("accounts:login"))
        if profile.is_kid:
            return HttpResponseForbidden("Parent tools need a parent PIN")
        request.parent = profile
        request.parent_remote = False
        return view(request, *args, **kwargs)

    return wrapper


def fresh_auth_required(return_to: str):
    """Sensitive changes from a phone or laptop need a recent passkey or code.

    On the kiosk the parent PIN just entered (and the 5-minute idle limit) does
    this job. `return_to` is the URL name to come back to after confirming.
    """

    def decorator(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            if request.parent_remote and not security.is_fresh(request):
                back = request.path if request.method == "GET" else reverse(return_to)
                return redirect(f"{reverse('accounts:reauth')}?{urlencode({'next': back})}")
            return view(request, *args, **kwargs)

        return wrapper

    return decorator


def audit_source(request) -> str:
    return "pwa" if getattr(request, "parent_remote", False) else "kiosk"


def can_set_pin(parent, target) -> bool:
    """Parents set kids' PINs and their own; only the admin parent sets another parent's."""
    return target.is_kid or target.pk == parent.pk or parent.is_admin
