"""Django settings for Family Hub.

All configuration comes from environment variables (see `.env.example`).
Secrets live only in `.env`, which is gitignored.
"""

from pathlib import Path
from urllib.parse import unquote, urlparse

from django.core.exceptions import ImproperlyConfigured

from config.env import env_bool, env_list, env_str

BASE_DIR = Path(__file__).resolve().parent.parent

DEBUG = env_bool("DJANGO_DEBUG", default=False)

SECRET_KEY = env_str("DJANGO_SECRET_KEY", default="")
if not SECRET_KEY:
    if not DEBUG:
        raise ImproperlyConfigured("DJANGO_SECRET_KEY must be set when DJANGO_DEBUG is false.")
    SECRET_KEY = "dev-only-insecure-key-do-not-use-in-production"  # noqa: S105

ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", default=["localhost", "127.0.0.1"])

INSTALLED_APPS = [
    "hub.accounts.apps.HubAdminConfig",  # Django admin, but only after MFA (ADR 0005)
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "hub.core",
    "hub.kiosk",
    "hub.lists",
    "hub.chores",
    "hub.parents",
    "hub.profiles",
    "hub.themes",
    "hub.audit",
    "hub.accounts",
    "django_otp",
    "django_otp.plugins.otp_totp",
    "django_otp_webauthn",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django_otp.middleware.OTPMiddleware",
    "hub.accounts.middleware.AccountSessionMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "hub.themes.context.theme",
            ],
        },
    },
]

ASGI_APPLICATION = "config.asgi.application"
WSGI_APPLICATION = "config.wsgi.application"


def _database_from_url(url: str) -> dict:
    parsed = urlparse(url)
    if parsed.scheme not in {"postgres", "postgresql"}:
        raise ImproperlyConfigured("DATABASE_URL must be a postgres:// URL.")
    return {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": parsed.path.lstrip("/"),
        "USER": unquote(parsed.username or ""),
        "PASSWORD": unquote(parsed.password or ""),
        "HOST": parsed.hostname or "",
        "PORT": str(parsed.port or 5432),
        "CONN_MAX_AGE": 60,
    }


DATABASES = {
    "default": _database_from_url(
        env_str("DATABASE_URL", default="postgres://hub:hub@localhost:5432/hub")
    )
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = env_str("TIME_ZONE", default="America/New_York")
USE_I18N = True
USE_TZ = True  # store UTC, render in TIME_ZONE

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}

# --- Home Assistant -------------------------------------------------------
# "mock" (default) runs the whole app from fixture data; "live" talks to HA.
HA_MODE = env_str("HA_MODE", default="mock").lower()
HA_URL = env_str("HA_URL", default="http://192.168.20.11:8123")
HA_TOKEN = env_str("HA_TOKEN", default="")  # never log this
HA_WEATHER_ENTITY = env_str("HA_WEATHER_ENTITY", default="weather.home")
HA_TIMEOUT_SECONDS = float(env_str("HA_TIMEOUT_SECONDS", default="5"))

# --- Live updates (milestone 13) -----------------------------------------
# Screens keep an SSE connection open and refresh a panel when its data changes.
# The timers above stay on as a fallback.
LIVE_UPDATES = env_bool("LIVE_UPDATES", default=True)
# Listen to HA's WebSocket event stream (shopping list, weather, calendars).
LIVE_HA_EVENTS = env_bool("LIVE_HA_EVENTS", default=True)
LIVE_MAX_CLIENTS = int(env_str("LIVE_MAX_CLIENTS", default="20"))
LIVE_HEARTBEAT_SECONDS = int(env_str("LIVE_HEARTBEAT_SECONDS", default="25"))

# --- Kiosk ---------------------------------------------------------------
HOUSEHOLD_NAME = env_str("HOUSEHOLD_NAME", default="Grant Family")
KIOSK_AGENDA_REFRESH_SECONDS = int(env_str("KIOSK_AGENDA_REFRESH_SECONDS", default="60"))
KIOSK_WEATHER_REFRESH_SECONDS = int(env_str("KIOSK_WEATHER_REFRESH_SECONDS", default="600"))
# Night mode: dim between these local times (HH:MM, may cross midnight).
KIOSK_NIGHT_START = env_str("KIOSK_NIGHT_START", default="21:00")
KIOSK_NIGHT_END = env_str("KIOSK_NIGHT_END", default="06:00")
# After a touch at night, stay bright this long before dimming again.
KIOSK_WAKE_SECONDS = int(env_str("KIOSK_WAKE_SECONDS", default="60"))
# ADR 0002: kiosk pages need an enrolled screen (or a signed-in parent). On by
# default whenever DEBUG is off.
KIOSK_REQUIRE_DEVICE = env_bool("KIOSK_REQUIRE_DEVICE", default=not DEBUG)
# HA to-do entity for the shopping list (ADR 0003)
SHOPPING_LIST_ENTITY = env_str("SHOPPING_LIST_ENTITY", default="todo.shopping_list")
# The shared calendar kids can add events to (tagged with their name).
KIOSK_FAMILY_CALENDAR = env_str("KIOSK_FAMILY_CALENDAR", default="calendar.family")
# First day of the week view: "sunday" (default) or "monday".
KIOSK_WEEK_STARTS_ON = env_str("KIOSK_WEEK_STARTS_ON", default="sunday").lower()
if KIOSK_WEEK_STARTS_ON not in {"sunday", "monday"}:
    raise ImproperlyConfigured("KIOSK_WEEK_STARTS_ON must be 'sunday' or 'monday'.")
KIOSK_KID_IDLE_SECONDS = int(env_str("KIOSK_KID_IDLE_SECONDS", default="120"))
KIOSK_PARENT_IDLE_SECONDS = int(env_str("KIOSK_PARENT_IDLE_SECONDS", default="300"))

# --- Parent sign-in on phones and laptops (ADR 0005) -----------------------
LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "parents:home"
AUTHENTICATION_BACKENDS = [
    "django.contrib.auth.backends.ModelBackend",
    "django_otp_webauthn.backends.WebAuthnBackend",
]
# The hub's hostname (ADR 0004). Passkeys are bound to it: changing it later
# means every parent registers their passkeys again.
HUB_HOSTNAME = env_str("HUB_HOSTNAME", default="localhost")
OTP_WEBAUTHN_RP_ID = HUB_HOSTNAME
OTP_WEBAUTHN_RP_NAME = HOUSEHOLD_NAME
OTP_WEBAUTHN_ALLOWED_ORIGINS = env_list(
    "HUB_ORIGINS",
    default=[f"https://{HUB_HOSTNAME}"] + (["http://localhost:8000"] if DEBUG else []),
)
OTP_TOTP_ISSUER = HOUSEHOLD_NAME
ACCOUNT_SESSION_HOURS = int(env_str("ACCOUNT_SESSION_HOURS", default="12"))
ACCOUNT_IDLE_MINUTES = int(env_str("ACCOUNT_IDLE_MINUTES", default="30"))
# Changing PINs, removing screens or sign-in methods needs a sign-in this recent.
ACCOUNT_REAUTH_MINUTES = int(env_str("ACCOUNT_REAUTH_MINUTES", default="10"))
ACCOUNT_MAX_FAILURES = 5
ACCOUNT_LOCKOUT_MINUTES = 15

# --- HTTPS (ADR 0004): Caddy terminates TLS for HUB_HOSTNAME -------------
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"
SESSION_COOKIE_HTTPONLY = True
SECURE_REFERRER_POLICY = "same-origin"
HUB_HTTPS = env_bool("HUB_HTTPS", default=False)
if HUB_HOSTNAME not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(HUB_HOSTNAME)
# uvicorn trusts X-Forwarded-Proto only from Caddy (FORWARDED_ALLOW_IPS), so
# request.is_secure() is true for requests that came in over TLS.
SESSION_COOKIE_SECURE = HUB_HTTPS
CSRF_COOKIE_SECURE = HUB_HTTPS
CSRF_TRUSTED_ORIGINS = [f"https://{HUB_HOSTNAME}"] if HUB_HTTPS else []
# One year, this hostname only (no includeSubDomains: the rest of the domain
# isn't ours to decide here).
SECURE_HSTS_SECONDS = 31_536_000 if HUB_HTTPS else 0

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": env_str("LOG_LEVEL", default="INFO")},
}
