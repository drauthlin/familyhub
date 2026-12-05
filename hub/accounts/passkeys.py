"""django-otp-webauthn views with Family Hub's rules: parents only, lockouts,
fresh re-auth before adding a passkey, audit entries (ADR 0005)."""

from __future__ import annotations

from django.urls import path
from django.views.i18n import JavaScriptCatalog
from django_otp_webauthn import exceptions
from django_otp_webauthn.views import (
    BeginCredentialAuthenticationView,
    BeginCredentialRegistrationView,
    CompleteCredentialAuthenticationView,
    CompleteCredentialRegistrationView,
)

from hub import audit
from hub.accounts import security


class AccountLocked(exceptions.OTPWebAuthnApiError):
    status_code = 403
    default_code = "account_locked"
    default_detail = "Too many tries. Wait a few minutes and try again."


class NotAllowedHere(exceptions.OTPWebAuthnApiError):
    status_code = 403
    default_code = "not_allowed"
    default_detail = "This account can't sign in here."


class ReauthRequired(exceptions.OTPWebAuthnApiError):
    status_code = 403
    default_code = "reauth_required"
    default_detail = "Confirm it's you first, then add the passkey."


class RegistrationMixin:
    def check_can_register(self):
        user = self.get_user()
        if not security.may_sign_in(user):
            raise NotAllowedHere()
        # The first factor can be added right after the setup sign-in; adding
        # another one needs a recent confirmation.
        if security.has_second_factor(user) and not security.is_fresh(self.request):
            raise ReauthRequired()


class BeginRegistration(RegistrationMixin, BeginCredentialRegistrationView):
    pass


class CompleteRegistration(RegistrationMixin, CompleteCredentialRegistrationView):
    def post(self, *args, **kwargs):
        response = super().post(*args, **kwargs)
        security.mark_verified(self.request)
        user = self.get_user()
        audit.record(
            "account.passkey_add",
            f"{user.get_username()} added a passkey",
            source="pwa",
            actor=security.parent_profile(user),
            actor_label=user.get_username(),
            request=self.request,
        )
        return response


class BeginAuthentication(BeginCredentialAuthenticationView):
    pass


class CompleteAuthentication(CompleteCredentialAuthenticationView):
    def check_device_usable(self, device):
        super().check_device_usable(device)
        if not security.may_sign_in(device.user):
            raise NotAllowedHere()
        if security.locked_seconds(device.user):
            raise AccountLocked()
        if self.request.user.is_authenticated and self.request.user.pk != device.user_id:
            raise NotAllowedHere()

    def complete_auth(self, device):
        was_signed_in = self.request.user.is_authenticated
        super().complete_auth(device)
        security.mark_verified(self.request)
        security.clear_failures(device.user)
        if was_signed_in:
            audit.record(
                "account.reauth",
                f"{device.user.get_username()} confirmed with a passkey",
                source="pwa",
                actor=security.parent_profile(device.user),
                actor_label=device.user.get_username(),
                request=self.request,
            )
        else:
            security.signed_in(self.request, device.user, "passkey")


urlpatterns = [
    path("registration/begin/", BeginRegistration.as_view(), name="credential-registration-begin"),
    path(
        "registration/complete/",
        CompleteRegistration.as_view(),
        name="credential-registration-complete",
    ),
    path(
        "authentication/begin/",
        BeginAuthentication.as_view(),
        name="credential-authentication-begin",
    ),
    path(
        "authentication/complete/",
        CompleteAuthentication.as_view(),
        name="credential-authentication-complete",
    ),
    path(
        "jsi18n/",
        JavaScriptCatalog.as_view(packages=["django_otp_webauthn"]),
        name="js-i18n-catalog",
    ),
]
