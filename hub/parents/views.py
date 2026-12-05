"""Parent tools: chores, people and PINs, points, screens, activity.

Every view needs an open parent view on the kiosk (parent PIN, ADR 0002) or a
parent signed in on a phone or laptop (ADR 0005). Every change is
audit-logged with the parent as the actor (CLAUDE.md). Values that are
secrets (PINs, device tokens) never go into the log.
"""

from __future__ import annotations

from django.conf import settings
from django.contrib import messages
from django.db import transaction
from django.http import HttpResponseBadRequest, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from hub import audit
from hub.audit.models import AuditLog
from hub.chores.models import Chore, PointsTransaction
from hub.chores.schedule import occurs_on
from hub.core import clock
from hub.kiosk.access import DEVICE_COOKIE, idle_limit_seconds
from hub.kiosk.context import base_context, screen_context
from hub.kiosk.models import KioskDevice, hash_token
from hub.parents.access import (
    audit_source,
    can_set_pin,
    fresh_auth_required,
    parent_required,
)
from hub.parents.forms import (
    ADJUST_CHOICES,
    ICONS,
    THEME_DURATIONS,
    ChoreForm,
    PinForm,
    PointsForm,
    ThemeForm,
)
from hub.profiles.models import Profile
from hub.themes import registry, resolver
from hub.themes.models import ThemeOverride

SECTIONS = [
    ("chores", "🧹 Chores"),
    ("people", "👪 People & PINs"),
    ("points", "⭐ Points"),
    ("screens", "🖥️ Screens"),
    ("themes", "🎨 Themes"),
    ("activity", "📜 Activity"),
]


def _page(request, template: str, section: str, **extra):
    now = clock.local_now()
    context = {
        **base_context(),
        **screen_context(now),
        "profile": request.parent,
        "idle_seconds": idle_limit_seconds(request.parent),
        "remote": request.parent_remote,
        "sections": SECTIONS,
        "section": section,
        **extra,
    }
    return render(request, template, context)


@require_GET
@parent_required
def home(request):
    return redirect("parents:chores")


# --- Chores -------------------------------------------------------------------------


@require_GET
@parent_required
def chores(request):
    today = clock.local_now().date()
    rows = Chore.objects.prefetch_related("assignees").order_by("-is_active", "title")
    for chore in rows:
        chore.today = occurs_on(chore, today)
    return _page(request, "parents/chores.html", "chores", chores=rows)


@require_http_methods(["GET", "POST"])
@parent_required
def chore_edit(request, chore_id: int | None = None):
    chore = get_object_or_404(Chore, pk=chore_id) if chore_id else None
    form = ChoreForm(
        request.POST or None,
        instance=chore,
        initial=None
        if chore
        else {"starts_on": clock.local_now().date(), "points": 2, "icon": "✅"},
    )
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            saved = form.save(commit=False)
            if chore is None:
                saved.created_by = request.parent
            saved.save()
            form.save_m2m()
            audit.record(
                "chore.update" if chore else "chore.create",
                f"{'Changed' if chore else 'Added'} chore {saved.title}",
                source=audit_source(request),
                actor=request.parent,
                target=saved,
                metadata={"fields": sorted(form.changed_data)},
                request=request,
            )
        messages.success(request, f"Saved “{saved.title}”")
        return redirect("parents:chores")
    return _page(request, "parents/chore_form.html", "chores", form=form, chore=chore, icons=ICONS)


@require_POST
@parent_required
def chore_toggle(request, chore_id: int):
    chore = get_object_or_404(Chore, pk=chore_id)
    chore.is_active = not chore.is_active
    chore.save(update_fields=["is_active", "updated_at"])
    audit.record(
        "chore.resume" if chore.is_active else "chore.pause",
        f"{'Resumed' if chore.is_active else 'Paused'} chore {chore.title}",
        source=audit_source(request),
        actor=request.parent,
        target=chore,
        request=request,
    )
    messages.success(request, f"{'Resumed' if chore.is_active else 'Paused'} “{chore.title}”")
    return redirect("parents:chores")


# --- People and PINs ----------------------------------------------------------------


@require_GET
@parent_required
def people(request):
    rows = list(Profile.objects.filter(is_active=True))
    for p in rows:
        p.can_set = can_set_pin(request.parent, p)
        p.locked = p.lock_remaining() is not None
    return _page(request, "parents/people.html", "people", people=rows)


@require_http_methods(["GET", "POST"])
@parent_required
@fresh_auth_required("parents:people")
def set_pin(request, slug: str):
    target = get_object_or_404(Profile, slug=slug, is_active=True)
    if not can_set_pin(request.parent, target):
        return HttpResponseForbidden("Only the admin parent can change another parent's PIN")
    form = PinForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        target.set_pin(form.cleaned_data["pin"])
        target.save(update_fields=["pin_hash", "failed_pin_attempts", "locked_until"])
        audit.record(
            "profile.pin_set",
            f"Set a new PIN for {target.display_name}",  # never the PIN itself
            source=audit_source(request),
            actor=request.parent,
            target=target,
            request=request,
        )
        messages.success(request, f"New PIN saved for {target.display_name}")
        return redirect("parents:people")
    return _page(request, "parents/pin_form.html", "people", form=form, target=target)


@require_POST
@parent_required
@fresh_auth_required("parents:people")
def unlock(request, slug: str):
    target = get_object_or_404(Profile, slug=slug, is_active=True)
    if not can_set_pin(request.parent, target):
        return HttpResponseForbidden("Only the admin parent can unlock another parent")
    target.failed_pin_attempts = 0
    target.locked_until = None
    target.save(update_fields=["failed_pin_attempts", "locked_until"])
    audit.record(
        "profile.unlock",
        f"Cleared the PIN lockout for {target.display_name}",
        source=audit_source(request),
        actor=request.parent,
        target=target,
        request=request,
    )
    messages.success(request, f"{target.display_name} can try their PIN again")
    return redirect("parents:people")


@require_POST
@parent_required
def theme_lock(request, slug: str):
    """Freeze a kid on the household theme, or let them pick their own again."""
    target = get_object_or_404(Profile, slug=slug, is_active=True)
    if not target.is_kid:
        return HttpResponseForbidden("Only kids' themes can be locked")
    value = request.POST.get("locked")
    if value not in ("0", "1"):
        return HttpResponseBadRequest("locked must be 0 or 1")
    locked = value == "1"
    if target.theme_locked != locked:
        target.theme_locked = locked
        target.save(update_fields=["theme_locked", "updated_at"])
        audit.record(
            "profile.theme_lock" if locked else "profile.theme_unlock",
            f"{'Locked' if locked else 'Unlocked'} {target.display_name}'s theme",
            source=audit_source(request),
            actor=request.parent,
            target=target,
            request=request,
        )
        state = "locked to the house theme" if locked else "unlocked"
        messages.success(request, f"{target.display_name}'s theme is {state}")
    return redirect("parents:people")


# --- Points -------------------------------------------------------------------------


@require_http_methods(["GET", "POST"])
@parent_required
def points(request):
    form = PointsForm(request.POST or None, initial={"delta": 1})
    if request.method == "POST" and form.is_valid():
        kid = form.cleaned_data["kid"]
        delta = form.cleaned_data["delta"]
        note = form.cleaned_data["note"]
        with transaction.atomic():
            PointsTransaction.objects.create(
                profile=kid,
                delta=delta,
                reason=PointsTransaction.Reason.MANUAL_ADJUST,
                created_by=request.parent,
                note=note,
            )
            audit.record(
                "points.adjust",
                f"{delta:+d} points for {kid.display_name}: {note}",
                source=audit_source(request),
                actor=request.parent,
                target=kid,
                metadata={"delta": delta},
                request=request,
            )
        messages.success(request, f"{delta:+d} for {kid.display_name}")
        return redirect("parents:points")
    balances = PointsTransaction.objects.balances()
    kids = list(Profile.objects.filter(is_active=True, role=Profile.Role.KID))
    for k in kids:
        k.points_balance = balances.get(k.pk, 0)
    recent = PointsTransaction.objects.select_related("profile", "created_by")[:12]
    return _page(
        request,
        "parents/points.html",
        "points",
        form=form,
        kids=kids,
        adjust_choices=ADJUST_CHOICES,
        recent=recent,
    )


# --- Screens (kiosk devices) ------------------------------------------------------------


def _this_device(request) -> KioskDevice | None:
    token = request.COOKIES.get(DEVICE_COOKIE)
    return KioskDevice.objects.filter(token_hash=hash_token(token)).first() if token else None


@require_GET
@parent_required
def screens(request):
    this = _this_device(request)
    return _page(
        request,
        "parents/screens.html",
        "screens",
        devices=KioskDevice.objects.all(),
        this_device=this,
        require_device=settings.KIOSK_REQUIRE_DEVICE,
    )


@require_POST
@parent_required
@fresh_auth_required("parents:screens")
def revoke_screen(request, device_id: int):
    device = get_object_or_404(KioskDevice, pk=device_id, is_active=True)
    this = _this_device(request)
    if this is not None and this.pk == device.pk:
        messages.error(request, "You can't remove the screen you're using.")
        return redirect("parents:screens")
    device.is_active = False
    device.save(update_fields=["is_active"])
    audit.record(
        "device.revoke",
        f"Removed kiosk screen {device.name}",
        source=audit_source(request),
        actor=request.parent,
        target=device,
        request=request,
    )
    messages.success(request, f"Removed “{device.name}”")
    return redirect("parents:screens")


# --- Themes ---------------------------------------------------------------------------


@require_http_methods(["GET", "POST"])
@parent_required
def themes(request):
    """What the screens are showing, plus a manual override and a short preview."""
    if request.method == "POST":
        return _themes_post(request)
    today = clock.local_now().date()
    override = ThemeOverride.current()
    return _page(
        request,
        "parents/themes.html",
        "themes",
        resolved=resolver.active_theme(today),
        override=override if override is not None and override.is_active_on(today) else None,
        themes=list(registry.THEMES.values()),
        durations=THEME_DURATIONS,
    )


def _themes_post(request):
    action = request.POST.get("action", "")
    if action == "clear":
        row = ThemeOverride.current()
        if row is not None:
            ThemeOverride.clear()
            name = getattr(registry.get(row.slug), "name", row.slug)
            audit.record(
                "theme.override_clear",
                f"Cleared the theme override (was {name})",
                source=audit_source(request),
                actor=request.parent,
                target=row,
                request=request,
            )
            messages.success(request, "Back to the automatic theme")
        return redirect("parents:themes")

    form = ThemeForm(request.POST)
    valid_durations = {value for value, _label in THEME_DURATIONS}
    if (
        action not in ("use", "preview")
        or not form.is_valid()
        or (action == "use" and request.POST.get("duration") not in valid_durations)
    ):
        messages.error(request, "Pick a theme, and for how long.")
        return redirect("parents:themes")
    theme = registry.THEMES[form.cleaned_data["theme"]]

    if action == "preview":
        resolver.set_preview(request, theme.slug)
        return redirect("parents:themes")

    today = clock.local_now().date()
    last_day = form.last_day(today)
    row = ThemeOverride.set(theme.slug, last_day, by=request.parent.display_name)
    until = f" until {last_day:%b} {last_day.day}" if last_day else ""
    audit.record(
        "theme.override",
        f"Set the household theme to {theme.name}{until}",
        source=audit_source(request),
        actor=request.parent,
        target=row,
        metadata={"slug": theme.slug, "ends_on": last_day.isoformat() if last_day else None},
        request=request,
    )
    messages.success(request, f"Showing {theme.name}{until}")
    return redirect("parents:themes")


# --- Activity (audit log, read-only) -------------------------------------------------


@require_GET
@parent_required
def activity(request):
    entries = AuditLog.objects.order_by("-occurred_at")[:60]
    return _page(request, "parents/activity.html", "activity", entries=entries)
