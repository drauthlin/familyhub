from datetime import date, timedelta

from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.core.validators import RegexValidator
from django.db import models

from hub.core import clock

PIN_RE = r"^\d{4}$"
COLOR_RE = r"^#[0-9A-Fa-f]{6}$"

# Birthdays keep only the month and day. The DateField needs a year, so every stored birthday
# uses this fixed leap year (which keeps Feb 29 valid). It is a placeholder, never a birth year.
BIRTHDAY_PLACEHOLDER_YEAR = 2000


def birthday_date(month: int, day: int) -> date:
    """The stored date for a birthday on `month`/`day`; ValueError if there is no such day."""
    return date(BIRTHDAY_PLACEHOLDER_YEAR, month, day)


class Profile(models.Model):
    class Role(models.TextChoices):
        PARENT = "parent", "Parent"
        KID = "kid", "Kid"

    slug = models.SlugField(unique=True)
    display_name = models.CharField(max_length=40)
    role = models.CharField(max_length=10, choices=Role.choices)
    is_admin = models.BooleanField(default=False)
    color = models.CharField(
        max_length=7, unique=True, validators=[RegexValidator(COLOR_RE, "Use #RRGGBB.")]
    )
    avatar = models.CharField(max_length=8, help_text="An emoji.")
    pin_hash = models.CharField(max_length=256, blank=True, editable=False)
    failed_pin_attempts = models.PositiveSmallIntegerField(default=0, editable=False)
    locked_until = models.DateTimeField(null=True, blank=True, editable=False)
    calendar_entity = models.CharField(
        max_length=100, blank=True, help_text="HA calendar entity, e.g. calendar.scott"
    )
    sort_order = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    theme = models.CharField(
        max_length=40,
        blank=True,
        default="",
        help_text="A theme slug, or blank to follow the household theme.",
    )
    theme_locked = models.BooleanField(
        default=False, help_text="A parent froze this person on the household theme."
    )
    birthday = models.DateField(
        null=True,
        blank=True,
        help_text=(
            "Optional. Only the month and day are kept (the year is a fixed placeholder); "
            "no age or birth year is stored or shown."
        ),
    )
    show_birthday = models.BooleanField(
        default=False,
        help_text="Opt-in: greet this person on the family screen on their birthday.",
    )
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        help_text="For people who sign in on their own phone (later).",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["sort_order", "id"]

    def __str__(self) -> str:
        return self.display_name

    @property
    def is_kid(self) -> bool:
        return self.role == self.Role.KID

    # --- PINs ------------------------------------------------------------
    @property
    def has_pin(self) -> bool:
        return bool(self.pin_hash)

    def set_pin(self, pin: str) -> None:
        """Hash and store a 4-digit PIN. The raw PIN is never stored."""
        if not isinstance(pin, str) or not RegexValidator(PIN_RE).regex.match(pin):
            raise ValueError("A PIN is exactly 4 digits.")
        self.pin_hash = make_password(pin)
        self.failed_pin_attempts = 0
        self.locked_until = None

    def lock_remaining(self) -> timedelta | None:
        if self.locked_until and self.locked_until > clock.now():
            return self.locked_until - clock.now()
        return None
