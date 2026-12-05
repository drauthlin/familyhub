"""Create or reset a parent's sign-in for phones and laptops (ADR 0005).

    docker compose exec web python manage.py parent_login scott

Prompts for a password (never echoed or logged). The parent then signs in once
with it and must add a passkey or an authenticator app before Parent tools open.
--reset-factors removes their passkeys and authenticator app (lost phone).
"""

import sys
from getpass import getpass

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django_otp.plugins.otp_totp.models import TOTPDevice
from django_otp_webauthn.models import WebAuthnCredential

from hub import audit
from hub.accounts.security import unlock
from hub.profiles.models import Profile

MIN_LENGTH = 12


class Command(BaseCommand):
    help = "Create or reset a parent's phone/laptop sign-in."
    stealth_options = ("stdin",)

    def add_arguments(self, parser):
        parser.add_argument("slug", help="The parent's profile slug, e.g. scott")
        parser.add_argument("--reset-factors", action="store_true")
        parser.add_argument(
            "--password-stdin", action="store_true", help="Read the password from stdin"
        )

    def handle(self, slug, reset_factors=False, password_stdin=False, **options):
        profile = Profile.objects.filter(slug=slug, is_active=True).first()
        if profile is None or profile.is_kid:
            raise CommandError(f"No active parent profile '{slug}'.")
        stream = options.get("stdin") or sys.stdin
        password = stream.readline().rstrip("\n") if password_stdin else getpass("Password: ")
        if not password_stdin and getpass("Again: ") != password:
            raise CommandError("The passwords don't match.")
        if len(password) < MIN_LENGTH:
            raise CommandError(f"Use at least {MIN_LENGTH} characters.")

        User = get_user_model()
        with transaction.atomic():
            user = profile.user or User(username=profile.slug)
            try:
                validate_password(password, user)
            except ValidationError as exc:
                raise CommandError(" ".join(exc.messages)) from None
            user.set_password(password)
            user.is_active = True
            if profile.is_admin:
                user.is_staff = True
                user.is_superuser = True
            user.save()
            if profile.user_id != user.pk:
                profile.user = user
                profile.save(update_fields=["user", "updated_at"])
            unlock(user)
            if reset_factors:
                TOTPDevice.objects.filter(user=user).delete()
                WebAuthnCredential.objects.filter(user=user).delete()
            audit.record(
                "account.reset" if reset_factors else "account.password_set",
                f"Sign-in {'reset' if reset_factors else 'password set'} for {profile.display_name}"
                " (command line)",
                source="system",
                target=profile,
            )
        self.stdout.write(
            self.style.SUCCESS(
                f"{profile.display_name} can sign in as '{user.username}'. "
                "Next: sign in at /account/login and add a passkey."
            )
        )
