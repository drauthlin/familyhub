from functools import wraps

from django.contrib.auth.views import redirect_to_login
from django.urls import reverse


def verified_staff_required(view):
    """Staff signed in with a second factor or passkey (ADR 0005), e.g. to enroll a screen."""

    @wraps(view)
    def wrapper(request, *args, **kwargs):
        user = request.user
        if user.is_authenticated and user.is_active and user.is_staff and user.is_verified():
            return view(request, *args, **kwargs)
        return redirect_to_login(request.get_full_path(), reverse("accounts:login"))

    return wrapper
