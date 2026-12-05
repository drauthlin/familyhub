"""Parent sign-in for phones and laptops (ADR 0005).

Sign in with a passkey, or with a password plus an authenticator-app code.
A brand-new parent account signs in once with its password and must add a
second factor before anything else opens.
"""

from __future__ import annotations

from base64 import b32encode
from functools import wraps

from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth import logout as auth_logout
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST
from django_otp import login as otp_login
from django_otp.plugins.otp_totp.models import TOTPDevice
from django_otp_webauthn.models import WebAuthnCredential

from hub import audit
from hub.accounts import security
from hub.kiosk.context import base_context

GENERIC_ERROR = "That username and password don't match."


def _context(request, **extra) -> dict:
    return {**base_context(), "user_profile": security.parent_profile(request.user), **extra}


def _safe_next(request, default: str) -> str:
    candidate = request.POST.get("next") or request.GET.get("next") or ""
    if url_has_allowed_host_and_scheme(
        candidate, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return candidate
    return default


def _locked_message(seconds: int) -> str:
    minutes = max(1, (seconds + 59) // 60)
    return f"Too many tries. Try again in {minutes} minute{'s' if minutes != 1 else ''}."


def fresh_required(view):
    """Signed-in views that change sign-in methods need a recent confirmation."""

    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not security.is_fresh(request):
            return redirect(f"{reverse('accounts:reauth')}?next={request.path}")
        return view(request, *args, **kwargs)

    return wrapper


# --- Sign in / out -------------------------------------------------------------------


@never_cache
@require_http_methods(["GET", "POST"])
def login_view(request):
    next_url = _safe_next(request, reverse("parents:home"))
    if request.user.is_authenticated and request.user.is_verified():
        return redirect(next_url)
    error = ""
    username = ""
    if request.method == "POST":
        username = request.POST.get("username", "").strip()
        password = request.POST.get("password", "")
        user = get_user_model().objects.filter(username__iexact=username).first()
        locked = security.locked_seconds(user) if user else 0
        if locked:
            error = _locked_message(locked)
        else:
            authed = authenticate(request, username=user.username if user else username,
                                  password=password)  # fmt: skip
            if authed is None or not security.may_sign_in(authed):
                if user is not None:
                    security.record_failure(user, request, "password")
                error = GENERIC_ERROR
            elif security.has_second_factor(authed):
                if security.confirmed_totp(authed) is None:
                    error = "This account signs in with a passkey. Use the passkey button."
                else:
                    security.set_pending(request, authed, next_url)
                    return redirect("accounts:login_code")
            else:
                # First sign-in of a new account: in, but only as far as setup.
                from django.contrib.auth import login as auth_login

                auth_login(request, authed, backend=security.MODEL_BACKEND)
                security.mark_verified(request)
                security.clear_failures(authed)
                security.signed_in(request, authed, "password, setup")
                return redirect("accounts:security")
    return render(
        request,
        "accounts/login.html",
        _context(request, error=error, username=username, next=next_url),
    )


@never_cache
@require_http_methods(["GET", "POST"])
def login_code_view(request):
    pending = security.pop_pending(request, keep=True)
    if pending is None:
        return redirect("accounts:login")
    user = get_user_model().objects.filter(pk=pending["user"], is_active=True).first()
    device = security.confirmed_totp(user) if user else None
    if device is None:
        security.pop_pending(request)
        return redirect("accounts:login")
    error = ""
    if request.method == "POST":
        locked = security.locked_seconds(user)
        allowed, _ = device.verify_is_allowed()
        if locked:
            error = _locked_message(locked)
        elif not allowed:
            error = "Too many wrong codes. Wait a little and try again."
        elif device.verify_token(request.POST.get("code", "").replace(" ", "")):
            security.pop_pending(request)
            security.complete_sign_in(request, user, device, "password + code")
            return redirect(pending["next"])
        else:
            security.record_failure(user, request, "code")
            error = "That code didn't work. Codes change every 30 seconds."
    return render(request, "accounts/login_code.html", _context(request, error=error))


@require_POST
def logout_view(request):
    if request.user.is_authenticated:
        audit.record(
            "account.signout",
            f"{request.user.get_username()} signed out",
            source="pwa",
            actor=security.parent_profile(request.user),
            actor_label=request.user.get_username(),
            request=request,
        )
    auth_logout(request)
    return redirect("accounts:login")


# --- Confirm it's you (re-auth) -----------------------------------------------------------


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def reauth_view(request):
    next_url = _safe_next(request, reverse("accounts:security"))
    device = security.confirmed_totp(request.user)
    error = ""
    if request.method == "POST" and device is not None:
        allowed, _ = device.verify_is_allowed()
        if not allowed:
            error = "Too many wrong codes. Wait a little and try again."
        elif device.verify_token(request.POST.get("code", "").replace(" ", "")):
            otp_login(request, device)
            security.mark_verified(request)
            audit.record(
                "account.reauth",
                f"{request.user.get_username()} confirmed with a code",
                source="pwa",
                actor=security.parent_profile(request.user),
                actor_label=request.user.get_username(),
                request=request,
            )
            return redirect(next_url)
        else:
            security.record_failure(request.user, request, "code")
            error = "That code didn't work."
    has_passkey = WebAuthnCredential.objects.filter(user=request.user, confirmed=True).exists()
    return render(
        request,
        "accounts/reauth.html",
        _context(
            request,
            error=error,
            next=next_url,
            has_totp=device is not None,
            has_passkey=has_passkey,
        ),  # fmt: skip
    )


# --- Sign-in methods -------------------------------------------------------------------


def _verified_or_setup(view):
    """Signed in, and either verified or still adding a first sign-in method."""

    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_verified() and security.has_second_factor(request.user):
            auth_logout(request)
            return redirect("accounts:login")
        return view(request, *args, **kwargs)

    return login_required(wrapper)


@never_cache
@_verified_or_setup
def security_view(request):
    passkeys = WebAuthnCredential.objects.filter(user=request.user).order_by("created_at")
    totp = security.confirmed_totp(request.user)
    return render(
        request,
        "accounts/security.html",
        _context(
            request,
            passkeys=passkeys,
            totp=totp,
            setup_needed=not security.has_second_factor(request.user),
            fresh=security.is_fresh(request),
        ),
    )


@never_cache
@_verified_or_setup
@require_http_methods(["GET", "POST"])
def totp_setup_view(request):
    if security.has_second_factor(request.user) and not security.is_fresh(request):
        return redirect(f"{reverse('accounts:reauth')}?next={request.path}")
    device = TOTPDevice.objects.filter(user=request.user, confirmed=False).first()
    if device is None:
        device = TOTPDevice.objects.create(
            user=request.user, name="Authenticator app", confirmed=False
        )
    error = ""
    if request.method == "POST":
        if device.verify_token(request.POST.get("code", "").replace(" ", "")):
            TOTPDevice.objects.filter(user=request.user).exclude(pk=device.pk).delete()
            device.confirmed = True
            device.save()
            if not request.user.is_verified():
                otp_login(request, device)
            security.mark_verified(request)
            audit.record(
                "account.totp_set",
                f"{request.user.get_username()} set up an authenticator app",
                source="pwa",
                actor=security.parent_profile(request.user),
                actor_label=request.user.get_username(),
                request=request,
            )
            return redirect("accounts:security")
        error = "That code didn't match. Check the time on your phone and try the newest code."
    secret = b32encode(device.bin_key).decode().rstrip("=")
    return render(
        request,
        "accounts/totp_setup.html",
        _context(
            request,
            secret=" ".join(secret[i : i + 4] for i in range(0, len(secret), 4)),
            otpauth_url=device.config_url,
            error=error,
        ),
    )


@require_POST
@_verified_or_setup
@fresh_required
def passkey_remove_view(request, pk: int):
    credential = WebAuthnCredential.objects.filter(user=request.user, pk=pk).first()
    if credential is not None:
        others = WebAuthnCredential.objects.filter(user=request.user, confirmed=True).exclude(pk=pk)
        if not others.exists() and security.confirmed_totp(request.user) is None:
            return render(
                request,
                "accounts/security.html",
                _context(
                    request,
                    passkeys=WebAuthnCredential.objects.filter(user=request.user),
                    totp=None,
                    fresh=True,
                    error="Add another way to sign in before removing your last passkey.",
                ),
                status=400,
            )
        name = credential.name or "Passkey"
        credential.delete()
        audit.record(
            "account.passkey_remove",
            f"{request.user.get_username()} removed a passkey ({name})",
            source="pwa",
            actor=security.parent_profile(request.user),
            actor_label=request.user.get_username(),
            request=request,
        )
    return redirect("accounts:security")
