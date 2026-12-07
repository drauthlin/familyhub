from django.contrib import messages
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods

from hub import audit
from hub.core import clock
from hub.kiosk.access import current_profile, idle_limit_seconds, kiosk_device_required
from hub.kiosk.context import base_context, screen_context
from hub.themes import registry, resolver


@require_GET
@never_cache
@kiosk_device_required
def theme_state(request):
    """Which theme this screen should be showing now. `theme.js` polls it."""
    resolved = resolver.for_request(request)
    data = {"theme": resolved.theme.slug}
    if resolved.greeting:
        data["greeting"] = resolved.greeting
    return JsonResponse(data)


@require_http_methods(["GET", "POST"])
@never_cache
@kiosk_device_required
def person_theme(request):
    """A person picks their own theme. It shows only on their own view."""
    profile = current_profile(request)
    if profile is None:
        return redirect("kiosk:family")
    choices = registry.choices_for(profile)
    if request.method == "POST":
        _save_choice(request, profile, choices)
        return redirect("kiosk:person_theme")
    now = clock.local_now()
    allowed = {t.slug for t in choices}
    context = {
        **base_context(),
        **screen_context(now),
        "profile": profile,
        "idle_seconds": idle_limit_seconds(profile),
        "choices": choices,
        "chosen": profile.theme if profile.theme in allowed else "",
        "locked": profile.is_kid and profile.theme_locked,
        "house": resolver.active_theme(now.date()),
    }
    return render(request, "themes/person_theme.html", context)


def _save_choice(request, profile, choices) -> None:
    if profile.is_kid and profile.theme_locked:  # a lock only applies to kids
        messages.error(request, "A parent has locked your theme.")
        return
    slug = request.POST.get("theme")
    if slug is None or (slug != "" and slug not in {t.slug for t in choices}):
        messages.error(request, "Pick one of the themes.")
        return
    if slug != profile.theme:
        theme = registry.get(slug)
        summary = (
            f"{profile.display_name} chose the {theme.name} theme"
            if theme
            else f"{profile.display_name} went back to the household theme"
        )
        with transaction.atomic():
            profile.theme = slug
            profile.save(update_fields=["theme", "updated_at"])
            audit.record(
                "profile.theme",
                summary,
                source="kiosk",
                actor=profile,
                target=profile,
                metadata={"slug": slug},
                request=request,
            )
    messages.success(request, "Saved")
