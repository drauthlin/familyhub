from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from hub import audit
from hub.accounts.access import verified_staff_required
from hub.chores.approvals import pending_queue
from hub.chores.models import PointsTransaction
from hub.chores.views import chores_context
from hub.core import clock
from hub.integrations.homeassistant import HomeAssistantError, get_adapter
from hub.kiosk.access import (
    DEVICE_COOKIE,
    DEVICE_COOKIE_MAX_AGE,
    current_profile,
    end_session,
    idle_limit_seconds,
    kiosk_device_required,
    start_session,
)
from hub.kiosk.agenda import build_today_agenda
from hub.kiosk.context import base_context, screen_context
from hub.kiosk.events import EventForm
from hub.kiosk.models import KioskDevice
from hub.kiosk.weather import build_weather_tile
from hub.kiosk.week import build_week, clamp_offset, week_start_for
from hub.lists.models import Note
from hub.live.bus import publish_on_commit
from hub.profiles.models import Profile
from hub.profiles.pins import verify_pin

MAX_AGENDA_ROWS = 8  # what fits at 1920x1080 without scrolling
MAX_PERSON_ROWS = 6


def _agenda_context(now) -> dict:
    agenda = build_today_agenda(get_adapter(), now)
    return {
        "agenda": agenda,
        "visible_items": agenda.items[:MAX_AGENDA_ROWS],
        "hidden_count": max(0, len(agenda.items) - MAX_AGENDA_ROWS),
    }


def _weather_context() -> dict:
    return {"weather": build_weather_tile(get_adapter(), settings.HA_WEATHER_ENTITY)}


# --- Family view ---------------------------------------------------------------


@require_GET
@kiosk_device_required
def family_view(request):
    end_session(request)  # the family view is always the shared screen
    now = clock.local_now()
    context = {
        **base_context(),
        **screen_context(now),
        **_agenda_context(now),
        **_weather_context(),
        "profiles": _with_balances(Profile.objects.filter(is_active=True)),
        "preview_notes": Note.objects.preview(now.date()),
    }
    return render(request, "kiosk/family.html", context)


@require_GET
@kiosk_device_required
def people_row_partial(request):
    """HTMX fragment: the avatar row with points, refreshed when points change."""
    profiles = _with_balances(Profile.objects.filter(is_active=True))
    return render(request, "kiosk/_panel_home.html#people", {"profiles": profiles})


def _with_balances(profiles) -> list[Profile]:
    balances = PointsTransaction.objects.balances()
    people = list(profiles)
    for p in people:
        p.points_balance = balances.get(p.pk, 0)
    return people


@require_GET
@kiosk_device_required
def agenda_partial(request):
    """HTMX fragment: just the agenda panel, refreshed on a timer."""
    context = {**base_context(), **_agenda_context(clock.local_now())}
    return render(request, "kiosk/_panel_home.html#agenda", context)


@require_GET
@kiosk_device_required
def weather_partial(request):
    """HTMX fragment: just the weather tile, refreshed on a slower timer."""
    context = {**base_context(), **_weather_context()}
    return render(request, "kiosk/_panel_home.html#weather", context)


# --- Week view -----------------------------------------------------------------

MAX_DAY_ROWS = 7  # per day column at 1920x1080


def _week_context(request) -> dict:
    offset = clamp_offset(request.GET.get("w", 0))
    week = build_week(get_adapter(), clock.local_now(), offset, settings.KIOSK_WEEK_STARTS_ON)
    days = [
        {
            "day": d,
            "items": d.items[:MAX_DAY_ROWS],
            "hidden_count": max(0, len(d.items) - MAX_DAY_ROWS),
        }
        for d in week.days
    ]
    return {"week": week, "days": days, "offset": offset}


@require_GET
@kiosk_device_required
def week_view(request):
    now = clock.local_now()
    context = {**base_context(), **screen_context(now), **_week_context(request)}
    return render(request, "kiosk/week.html", context)


@require_GET
@kiosk_device_required
def week_partial(request):
    """HTMX fragment: the week grid, for arrows and the refresh timer."""
    return render(
        request, "kiosk/_panel_week.html#grid", {**base_context(), **_week_context(request)}
    )


# --- PIN switching -------------------------------------------------------------


def _pin_pad(request, profile, error="", locked_for=None, status=200):
    minutes = None
    if locked_for is not None:
        minutes = max(1, -(-int(locked_for.total_seconds()) // 60))  # round up
    return render(
        request,
        "kiosk/pin_pad.html",
        {"profile": profile, "error": error, "locked_minutes": minutes},
        status=status,
    )


@require_http_methods(["GET", "POST"])
@kiosk_device_required
def pin_view(request, slug):
    profile = get_object_or_404(Profile, slug=slug, is_active=True)
    if request.method == "GET":
        return _pin_pad(request, profile, locked_for=profile.lock_remaining())

    pin = request.POST.get("pin", "")
    result = verify_pin(profile.pk, pin, request=request)
    if result.ok:
        start_session(request, profile)
        response = HttpResponse(status=204)
        response["HX-Redirect"] = "/me"
        return response
    if result.locked_for:
        return _pin_pad(request, profile, locked_for=result.locked_for)
    left = result.attempts_left
    return _pin_pad(
        request, profile, error=f"That's not it. {left} {'try' if left == 1 else 'tries'} left."
    )


# --- Person view ---------------------------------------------------------------


@require_GET
@kiosk_device_required
def person_view(request):
    profile = current_profile(request)
    if profile is None:
        return redirect("kiosk:family")
    now = clock.local_now()
    agenda = build_today_agenda(get_adapter(), now)
    mine = [i for i in agenda.items if i.owner_slug in (profile.slug, None)]
    context = {
        **base_context(),
        **screen_context(now),
        "profile": profile,
        "agenda": agenda,
        "items": mine[:MAX_PERSON_ROWS],
        "hidden_count": max(0, len(mine) - MAX_PERSON_ROWS),
        "idle_seconds": idle_limit_seconds(profile),
        **chores_context(profile, now.date()),
        "pending_count": 0 if profile.is_kid else pending_queue().count(),
    }
    return render(request, "kiosk/person.html", context)


# --- Add an event (written through HA) -----------------------------------------------


@require_http_methods(["GET", "POST"])
@kiosk_device_required
def add_event_view(request):
    profile = current_profile(request)
    if profile is None:
        return redirect("kiosk:family")
    now = clock.local_now()
    adapter = get_adapter()
    error = ""
    try:
        calendars = adapter.list_calendars()
    except HomeAssistantError:
        calendars = []
        error = "The calendar is offline right now. Try again in a minute."

    form = EventForm(request.POST or None, profile=profile, calendars=calendars, today=now.date())
    if request.method == "POST" and not error and form.is_valid():
        calendar_id, event = form.to_event(now.tzinfo)
        try:
            adapter.create_event(calendar_id, event)
        except HomeAssistantError:
            error = "Couldn't save it to the calendar. Please try again."
        else:
            publish_on_commit("calendar")
            audit.record(
                "event.create",
                f'Added "{event.summary}" to {calendar_id}',
                source="kiosk",
                actor=profile,
                metadata={
                    "calendar": calendar_id,
                    "date": form.cleaned_data["day"].isoformat(),
                    "all_day": bool(form.cleaned_data.get("all_day")),
                },
                request=request,
            )
            messages.success(request, f"Added “{form.cleaned_data['title']}”")
            this_week = week_start_for(now.date(), settings.KIOSK_WEEK_STARTS_ON)
            event_week = week_start_for(form.cleaned_data["day"], settings.KIOSK_WEEK_STARTS_ON)
            offset = (event_week - this_week).days // 7
            return redirect(f"{reverse('kiosk:week')}?w={offset}")

    context = {
        **base_context(),
        **screen_context(now),
        "profile": profile,
        "form": form,
        "error": error,
        "no_calendars": not form.fields["calendar"].choices,
        "family_calendar": settings.KIOSK_FAMILY_CALENDAR,
        "idle_seconds": idle_limit_seconds(profile),
        "today": now.date(),
        "tomorrow": now.date() + timedelta(days=1),
    }
    return render(request, "kiosk/add_event.html", context)


# --- Device enrollment (ADR 0002) -----------------------------------------------


@require_http_methods(["GET", "POST"])
@verified_staff_required
def enroll_view(request):
    if request.method == "GET":
        return render(request, "kiosk/enroll.html", {"household_name": settings.HOUSEHOLD_NAME})

    name = request.POST.get("name", "").strip()[:60] or "Kiosk"
    device, token = KioskDevice.enroll(name, enrolled_by=request.user.get_username())
    audit.record(
        "kiosk.enroll",
        f'Enrolled screen "{device.name}"',
        source="admin",
        target=device,
        request=request,
    )
    response = redirect("kiosk:family")
    response.set_cookie(
        DEVICE_COOKIE,
        token,
        max_age=DEVICE_COOKIE_MAX_AGE,
        httponly=True,
        samesite="Lax",
        secure=request.is_secure(),
    )
    return response


@require_POST
@verified_staff_required
def unenroll_view(request):
    device = KioskDevice.from_token(request.COOKIES.get(DEVICE_COOKIE))
    if device:
        device.is_active = False
        device.save(update_fields=["is_active"])
        audit.record(
            "kiosk.unenroll",
            f'Un-enrolled screen "{device.name}"',
            source="admin",
            target=device,
            request=request,
        )
    response = redirect("kiosk:enroll")
    response.delete_cookie(DEVICE_COOKIE)
    return response
