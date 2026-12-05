# M16 Stage B: Per-Person Themes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Each person can pick their own theme from their own view (kids from a short list, parents from all), the choice shows whenever their view is open after their PIN, and a parent can lock a kid back onto the household theme.

**Architecture:** Two new `Profile` fields (`theme`, `theme_locked`). The resolver learns about a profile: a valid, allowed, unlocked personal theme comes first. `for_request` finds the person from the open kiosk session without extending it, so every page rendered while someone's view is open (and `/kiosk/theme`) uses their theme, and the shared family view (`/`, which ends the session) keeps the household theme. A picker page at `/me/theme` and a lock button on the parent People page complete it.

**Tech Stack:** Django 6.1 server-rendered templates, pytest-django against the mock HA adapter (`HA_MODE=mock`), ruff (line length 100), Docker (image COPYs code, no bind mount, so run tests with `docker compose run --rm --build web pytest -q`).

Spec: [2026-12-05-themes-design.md](../specs/2026-12-05-themes-design.md), section "Stage B". Stage A (household themes) is merged; this plan builds on `hub.themes` as it stands on `main`.

## Global Constraints

- Resolution order for a person's own view, highest first: a 30-second preview, the person's own theme, then the stage A order (manual override, holiday, season). The shared family view never uses a personal theme.
- Kids choose from **Default and the four seasons**; parents choose from **all** themes. Server-side checks enforce this, not just the UI.
- A locked kid (`theme_locked`) gets the household theme and cannot change it. Locking applies to kids only through the UI.
- Choosing and locking are audit-logged (`hub.audit.record`): choosing with the person as actor (source `kiosk`), locking with the parent as actor (`audit_source(request)`). Saving the same value again writes nothing.
- Looking up the person for theming must not keep an idle kid session alive: use `current_profile(request, touch=False)`.
- Per-person colors (`--who`) never change with a theme (stage A rule; nothing in this stage touches it). Touch targets at least 56px. Night mode is unchanged.
- No new dependency and no new outbound call. No new CSS variables.
- ruff: line length 100; rules E, F, I, UP, B, DJ, S, SIM. Container `ruff format` does not change host files: hand-format, and check with `docker compose run --rm --build web ruff check hub tests config && docker compose run --rm web ruff format --check hub tests config` (never run ruff on `.`: it trips on scratch files in `.superpowers`).
- Commit messages end with: `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`.
- Branch: `m16b-person-themes`.

## File Structure

Create:
- `hub/profiles/migrations/0002_profile_theme.py`
- `hub/themes/templates/themes/person_theme.html`
- `tests/test_person_themes.py`, `tests/test_person_theme_picker.py`, `tests/test_person_theme_lock.py`

Modify:
- `hub/profiles/models.py` (two fields)
- `hub/themes/registry.py` (`Theme.kid_ok`, `choices_for`)
- `hub/themes/resolver.py` (profile-aware resolution, `for_request` finds the person)
- `hub/themes/views.py` (`person_theme`)
- `hub/kiosk/urls.py` (route), `hub/kiosk/templates/kiosk/person.html` (button)
- `hub/parents/views.py`, `hub/parents/urls.py`, `hub/parents/templates/parents/people.html` (lock)
- `README.md`, `docs/phase2-plan.md`

---

### Task 1: Personal themes in the model, registry and resolver

**Files:**
- Modify: `hub/profiles/models.py`, `hub/themes/registry.py`, `hub/themes/resolver.py`
- Create: `hub/profiles/migrations/0002_profile_theme.py`
- Test: `tests/test_person_themes.py`

**Interfaces:**
- Consumes (stage A): `registry.THEMES/get/DEFAULT`, `resolver.Resolved`, `resolver._resolve`, `resolver._preview`, `hub.kiosk.access.current_profile`.
- Produces:
  - `Profile.theme: str` (blank = follow the household theme), `Profile.theme_locked: bool`.
  - `registry.Theme.kid_ok -> bool`; `registry.choices_for(profile) -> list[Theme]` (kids: Default and the four seasons, in registry order; parents: all).
  - `resolver.personal_theme(profile) -> Theme | None`.
  - `resolver.active_theme(today, profile=None) -> Resolved` (a personal theme gives `source="person"`, `reason="Your own theme"`).
  - `resolver.for_request(request)` now finds the person from the open kiosk session (no touch) when there is no preview.

- [ ] **Step 1: Write the failing tests**

Create `tests/test_person_themes.py`:

```python
"""Personal themes: resolution and what the kiosk shows (M16 stage B)."""

from datetime import date

import pytest

from hub.kiosk.access import SESSION_LAST_SEEN
from hub.profiles.models import Profile
from hub.themes import registry, resolver
from hub.themes.models import ThemeOverride

from .conftest import FROZEN_NOW

pytestmark = pytest.mark.usefixtures("household", "frozen_now")  # Wed 2026-12-02: winter

DEC_2 = date(2026, 12, 2)


def person(slug):
    return Profile.objects.get(slug=slug)


def pick(profile, slug, locked=False):
    profile.theme = slug
    profile.theme_locked = locked
    profile.save()


def enter_pin(client, slug, pin="1234"):
    return client.post(f"/kiosk/pin/{slug}", {"pin": pin})


# --- Registry ---------------------------------------------------------------------------


def test_kids_choose_from_default_and_seasons_parents_from_everything():
    kid_slugs = [t.slug for t in registry.choices_for(person("brian"))]
    assert kid_slugs == ["default", "winter", "spring", "summer", "autumn"]
    assert [t.slug for t in registry.choices_for(person("kathleen"))] == list(registry.THEMES)


# --- Resolution -------------------------------------------------------------------------


def test_a_chosen_theme_beats_the_household_theme():
    ThemeOverride.set("christmas", None, by="Scott")
    brian = person("brian")
    pick(brian, "autumn")
    result = resolver.active_theme(DEC_2, profile=brian)
    assert result.theme.slug == "autumn"
    assert (result.source, result.reason) == ("person", "Your own theme")
    assert resolver.active_theme(DEC_2).theme.slug == "christmas"  # the house is unchanged


@pytest.mark.parametrize(
    ("slug", "locked"),
    [
        ("", False),  # follows the house
        ("autumn", True),  # a parent locked it
        ("halloween", False),  # kids may not use holiday themes
        ("nope", False),  # no longer in the registry
    ],
)
def test_household_theme_applies_when_no_usable_choice(slug, locked):
    brian = person("brian")
    pick(brian, slug, locked)
    result = resolver.active_theme(DEC_2, profile=brian)
    assert (result.theme.slug, result.source) == ("winter", "season")


def test_parents_may_choose_holiday_themes():
    kathleen = person("kathleen")
    pick(kathleen, "halloween")
    assert resolver.active_theme(DEC_2, profile=kathleen).theme.slug == "halloween"


def test_a_person_can_choose_the_plain_default_look():
    brian = person("brian")
    pick(brian, "default")
    assert resolver.active_theme(DEC_2, profile=brian).theme is registry.DEFAULT


def test_errors_with_a_profile_still_fall_back_to_default(monkeypatch):
    def boom(profile):
        raise RuntimeError("bad profile")

    monkeypatch.setattr(resolver, "personal_theme", boom)
    result = resolver.active_theme(DEC_2, profile=person("brian"))
    assert (result.theme, result.source) == (registry.DEFAULT, "default")


# --- On the kiosk -----------------------------------------------------------------------


def test_person_view_uses_their_theme(client):
    pick(person("brian"), "autumn")
    enter_pin(client, "brian")
    html = client.get("/me").content.decode()
    assert 'data-theme="autumn"' in html
    assert "--bg:#1c0f08" in html


def test_family_view_ignores_personal_themes_and_ends_the_session(client):
    pick(person("brian"), "autumn")
    enter_pin(client, "brian")
    assert 'data-theme="winter"' in client.get("/").content.decode()
    assert 'data-theme="winter"' in client.get("/week").content.decode()  # session is over


def test_standalone_pages_follow_an_open_person_session(client):
    pick(person("brian"), "autumn")
    enter_pin(client, "brian")
    assert 'data-theme="autumn"' in client.get("/week").content.decode()


def test_theme_endpoint_follows_the_person_without_keeping_the_session_alive(client):
    pick(person("brian"), "autumn")
    enter_pin(client, "brian")
    before = client.session[SESSION_LAST_SEEN]
    assert client.get("/kiosk/theme").json() == {"theme": "autumn"}
    assert client.session[SESSION_LAST_SEEN] == before


def test_an_idle_session_gets_the_household_theme(client):
    pick(person("brian"), "autumn")
    enter_pin(client, "brian")
    session = client.session
    session[SESSION_LAST_SEEN] = FROZEN_NOW.timestamp() - 10_000
    session.save()
    assert client.get("/kiosk/theme").json() == {"theme": "winter"}


def test_a_preview_beats_a_personal_theme(client):
    pick(person("kathleen"), "autumn")
    enter_pin(client, "kathleen")
    client.post("/parent/themes", {"action": "preview", "theme": "easter"})
    assert 'data-theme="easter"' in client.get("/me").content.decode()
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `docker compose run --rm --build web pytest tests/test_person_themes.py -q`
Expected: failures (`Profile` has no `theme`, `choices_for` missing, `active_theme` takes no `profile`).

- [ ] **Step 3: Write the code**

In `hub/profiles/models.py`, add two fields to `Profile` right after `is_active`:

```python
    theme = models.CharField(
        max_length=40,
        blank=True,
        default="",
        help_text="A theme slug, or blank to follow the household theme.",
    )
    theme_locked = models.BooleanField(
        default=False, help_text="A parent froze this person on the household theme."
    )
```

Create `hub/profiles/migrations/0002_profile_theme.py` (written by hand; the container cannot write to the host):

```python
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("profiles", "0001_initial")]

    operations = [
        migrations.AddField(
            model_name="profile",
            name="theme",
            field=models.CharField(
                blank=True,
                default="",
                help_text="A theme slug, or blank to follow the household theme.",
                max_length=40,
            ),
        ),
        migrations.AddField(
            model_name="profile",
            name="theme_locked",
            field=models.BooleanField(
                default=False, help_text="A parent froze this person on the household theme."
            ),
        ),
    ]
```

In `hub/themes/registry.py`, add to `Theme` (next to `swatch`):

```python
    @property
    def kid_ok(self) -> bool:
        """Kids pick from Default and the four seasons; holiday themes are for parents."""
        return self.kind in ("default", "season")
```

and below `get()` at the bottom of the module:

```python
def choices_for(profile) -> list[Theme]:
    """The themes this person may pick, in registry order."""
    return [t for t in THEMES.values() if t.kid_ok or not profile.is_kid]
```

In `hub/themes/resolver.py`:

- Add the import `from hub.kiosk.access import current_profile` (keep imports sorted).
- Update the `Resolved.source` comment to include `"person"`.
- Add `personal_theme` above `active_theme`:

```python
def personal_theme(profile) -> Theme | None:
    """The theme this person chose, if they may still use it (None means follow the house)."""
    if profile is None or not profile.theme or profile.theme_locked:
        return None
    theme = registry.get(profile.theme)
    if theme is None or (profile.is_kid and not theme.kid_ok):
        return None
    return theme
```

- Replace `active_theme` with:

```python
def active_theme(today: date, profile=None) -> Resolved:
    """The theme for `today`, for this person if given. Never raises: errors mean Default."""
    try:
        personal = personal_theme(profile)
        if personal is not None:
            return Resolved(personal, "Your own theme", "person")
        return _resolve(today)
    except Exception:
        log.warning("Theme resolution failed; using the Default theme", exc_info=True)
        return Resolved(registry.DEFAULT, "Default look (theme error)", "default")
```

- Replace `for_request` with:

```python
def _open_profile(request):
    """Whoever's view is open on this screen, without keeping an idle session alive."""
    try:
        if getattr(request, "session", None) is None:
            return None
        return current_profile(request, touch=False)
    except Exception:
        log.warning("Could not look up the open person view; using the household theme", exc_info=True)
        return None


def for_request(request) -> Resolved:
    """What this browser should show now: a live preview, else the open person's theme,
    else the household theme."""
    try:
        if getattr(request, "session", None) is not None:
            preview = _preview(request)
            if preview is not None:
                return preview
    except Exception:
        log.warning("Theme preview failed; ignoring it", exc_info=True)
    return active_theme(clock.local_now().date(), _open_profile(request))
```

(`ruff format` will want the long `log.warning(...)` call in `_open_profile` split over lines; format it that way.)

- [ ] **Step 4: Run the tests to verify they pass**

Run: `docker compose run --rm --build web pytest tests/test_person_themes.py tests/test_themes_resolver.py tests/test_themes_render.py -q`
Expected: all pass. (`test_migrations_are_up_to_date` in `tests/test_themes_resolver.py` proves the hand-written migration matches the model.) Then the full suite: `docker compose run --rm --build web pytest -q`.

- [ ] **Step 5: Lint and commit**

Run: `docker compose run --rm --build web ruff check hub tests config && docker compose run --rm web ruff format --check hub tests config`

```bash
git add hub tests
git commit -m "M16B: personal theme field, kid-friendly choices and profile-aware resolver

Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

### Task 2: The theme picker on a person's view

**Files:**
- Create: `hub/themes/templates/themes/person_theme.html`
- Modify: `hub/themes/views.py`, `hub/kiosk/urls.py`, `hub/kiosk/templates/kiosk/person.html`
- Test: `tests/test_person_theme_picker.py`

**Interfaces:**
- Consumes: `registry.choices_for`, `registry.get`, `resolver.active_theme(today)` (the household theme, for display), `hub.kiosk.access.current_profile`, `kiosk_device_required`, `idle_limit_seconds`, `base_context`, `screen_context`, `hub.audit.record`.
- Produces: `GET/POST /me/theme` (URL name `kiosk:person_theme`); audit action `profile.theme`; a "🎨 My theme" button on `/me`.

POST body: `theme` = a theme slug the person may use, or the empty string for "Same as the house".

- [ ] **Step 1: Write the failing tests**

Create `tests/test_person_theme_picker.py`:

```python
"""A person picks their own theme from their own view (M16 stage B)."""

import pytest

from hub.audit.models import AuditLog
from hub.profiles.models import Profile

pytestmark = pytest.mark.usefixtures("household", "frozen_now")  # Wed 2026-12-02: winter


def person(slug):
    return Profile.objects.get(slug=slug)


def enter_pin(client, slug, pin="1234"):
    return client.post(f"/kiosk/pin/{slug}", {"pin": pin})


def entries():
    return list(AuditLog.objects.filter(action="profile.theme"))


# --- Access ------------------------------------------------------------------------------


def test_needs_an_open_person_view(client):
    assert client.get("/me/theme")["Location"] == "/"
    assert client.post("/me/theme", {"theme": "autumn"})["Location"] == "/"


def test_needs_an_enrolled_screen(client, settings):
    settings.KIOSK_REQUIRE_DEVICE = True
    assert client.get("/me/theme").status_code == 403


def test_person_view_links_to_the_picker(client):
    enter_pin(client, "brian")
    assert 'href="/me/theme"' in client.get("/me").content.decode()


# --- What each person sees ---------------------------------------------------------------


def test_kids_see_the_short_list(client):
    enter_pin(client, "brian")
    html = client.get("/me/theme").content.decode()
    assert "Same as the house" in html
    for name in ("Default", "Winter", "Spring", "Summer", "Autumn"):
        assert name in html
    assert "Halloween" not in html and "Christmas" not in html


def test_parents_see_every_theme(client):
    enter_pin(client, "kathleen")
    html = client.get("/me/theme").content.decode()
    for name in ("Halloween", "Christmas", "Easter", "Thanksgiving"):
        assert name in html


def test_the_current_choice_is_marked(client):
    brian = person("brian")
    brian.theme = "autumn"
    brian.save()
    enter_pin(client, "brian")
    html = client.get("/me/theme").content.decode()
    assert 'value="autumn" checked' in html
    assert 'value="" checked' not in html


# --- Choosing -----------------------------------------------------------------------------


def test_choose_a_theme(client):
    enter_pin(client, "brian")
    r = client.post("/me/theme", {"theme": "autumn"})
    assert r.status_code == 302 and r["Location"] == "/me/theme"
    assert person("brian").theme == "autumn"
    (entry,) = entries()
    assert entry.actor.slug == "brian" and "Autumn" in entry.summary
    assert entry.metadata == {"slug": "autumn"}
    assert entry.source == "kiosk"
    assert 'data-theme="autumn"' in client.get("/me").content.decode()


def test_go_back_to_the_house_theme(client):
    brian = person("brian")
    brian.theme = "autumn"
    brian.save()
    enter_pin(client, "brian")
    client.post("/me/theme", {"theme": ""})
    assert person("brian").theme == ""
    (entry,) = entries()
    assert "household theme" in entry.summary
    assert 'data-theme="winter"' in client.get("/me").content.decode()


def test_choosing_the_same_thing_again_is_not_logged(client):
    enter_pin(client, "brian")
    client.post("/me/theme", {"theme": "autumn"})
    client.post("/me/theme", {"theme": "autumn"})
    assert len(entries()) == 1


def test_parents_can_choose_holiday_themes(client):
    enter_pin(client, "kathleen")
    client.post("/me/theme", {"theme": "halloween"})
    assert person("kathleen").theme == "halloween"


@pytest.mark.parametrize("data", [{"theme": "halloween"}, {"theme": "nope"}, {}])
def test_kids_cannot_pick_what_they_may_not_use(client, data):
    enter_pin(client, "brian")
    r = client.post("/me/theme", data)
    assert r.status_code == 302
    assert person("brian").theme == "" and not entries()


# --- Locked --------------------------------------------------------------------------------


def test_a_locked_kid_sees_why_and_cannot_change_it(client):
    brian = person("brian")
    brian.theme_locked = True
    brian.save()
    enter_pin(client, "brian")
    html = client.get("/me/theme").content.decode()
    assert "Locked by a parent" in html
    assert 'type="radio"' not in html
    client.post("/me/theme", {"theme": "autumn"})
    assert person("brian").theme == "" and not entries()
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `docker compose run --rm --build web pytest tests/test_person_theme_picker.py -q`
Expected: failures (404 for `/me/theme`).

- [ ] **Step 3: Write the code**

Replace `hub/themes/views.py` with:

```python
from django.contrib import messages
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
    return JsonResponse({"theme": resolver.for_request(request).theme.slug})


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
        "house": resolver.active_theme(now.date()),
    }
    return render(request, "themes/person_theme.html", context)


def _save_choice(request, profile, choices) -> None:
    if profile.theme_locked:
        messages.error(request, "A parent has locked your theme.")
        return
    slug = request.POST.get("theme")
    if slug is None or (slug != "" and slug not in {t.slug for t in choices}):
        messages.error(request, "Pick one of the themes.")
        return
    if slug != profile.theme:
        profile.theme = slug
        profile.save(update_fields=["theme", "updated_at"])
        theme = registry.get(slug)
        summary = (
            f"{profile.display_name} chose the {theme.name} theme"
            if theme
            else f"{profile.display_name} went back to the household theme"
        )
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
```

In `hub/kiosk/urls.py` add, next to the other `me` routes:

```python
    path("me/theme", theme_views.person_theme, name="person_theme"),
```

(`theme_views` is already imported there from stage A.)

In `hub/kiosk/templates/kiosk/person.html`, in the `person-actions` aside right after the Notes link, add:

```html
    <a class="done-button add-event-button" href="{% url 'kiosk:person_theme' %}">🎨 My theme</a>
```

Create `hub/themes/templates/themes/person_theme.html`:

```html
{% extends "base.html" %}
{% load static %}

{% block title %}My theme · {{ household_name }}{% endblock %}
{% block head %}
  <script src="{% static 'js/night.js' %}" defer></script>
  <script src="{% static 'js/idle.js' %}" defer></script>
{% endblock %}
{% block body_class %}kiosk person{% if profile.is_kid %} is-kid{% endif %}{% if is_night %} is-night{% endif %}{% endblock %}
{% block body_attrs %}style="--who: {{ profile.color }}" data-tz="{{ time_zone }}" data-night-start="{{ night_start }}" data-night-end="{{ night_end }}" data-wake-seconds="{{ wake_seconds }}" data-idle-seconds="{{ idle_seconds }}" data-idle-url="{% url 'kiosk:family' %}"{% endblock %}

{% block body %}
<main class="parent-view">
  <header class="week-bar">
    <a class="nav-button" href="{% url 'kiosk:person' %}">← Back</a>
    <h1 class="week-title">🎨 My theme <span class="week-range">{{ profile.avatar }} {{ profile.display_name }}</span></h1>
  </header>
  {% for message in messages %}<p class="toast{% if message.level_tag == 'error' %} is-error{% endif %}" role="status">{{ message }}</p>{% endfor %}
  <section class="parent-panel">
    {% if profile.theme_locked %}
      <p class="panel-note">🔒 Locked by a parent. Your screen uses the house theme: <strong>{{ house.theme.name }}</strong>.</p>
    {% else %}
      <p class="panel-note">Pick a look for your own screen. The front-door screen keeps the house theme ({{ house.theme.name }}).</p>
      <form method="post" class="admin-form theme-form">
        {% csrf_token %}
        <ul class="admin-list">
          <li class="admin-row">
            <label class="theme-choice">
              <input type="radio" name="theme" value=""{% if not chosen %} checked{% endif %}>
              <span class="theme-swatch" aria-hidden="true">{% for color in house.theme.swatch %}<i style="background: {{ color }}"></i>{% endfor %}</span>
              <span class="admin-main">
                <span class="admin-title">Same as the house</span>
                <span class="admin-meta">{{ house.theme.name }}</span>
              </span>
            </label>
          </li>
          {% for t in choices %}
            <li class="admin-row">
              <label class="theme-choice">
                <input type="radio" name="theme" value="{{ t.slug }}"{% if t.slug == chosen %} checked{% endif %}>
                <span class="theme-swatch" aria-hidden="true">{% for color in t.swatch %}<i style="background: {{ color }}"></i>{% endfor %}</span>
                <span class="admin-main">
                  <span class="admin-title">{{ t.name }}{% if t.motif %} <span aria-hidden="true">{{ t.motif }}</span>{% endif %}</span>
                  <span class="admin-meta">{{ t.get_kind_label }}</span>
                </span>
              </label>
            </li>
          {% endfor %}
        </ul>
        <div class="form-actions">
          <button type="submit" class="done-button">Use this theme</button>
        </div>
      </form>
    {% endif %}
  </section>
</main>
<div class="night-overlay" data-night-overlay aria-hidden="true"></div>
{% endblock %}
```

(The tile styles `.theme-choice`, `.theme-swatch`, `.admin-row`, `.parent-view` and friends already exist from stage A and the parent tools; no new CSS.)

- [ ] **Step 4: Run the tests to verify they pass**

Run: `docker compose run --rm --build web pytest tests/test_person_theme_picker.py tests/test_person_themes.py tests/test_themes_render.py -q`
Expected: all pass. Then the full suite: `docker compose run --rm --build web pytest -q`.

- [ ] **Step 5: Look at it in a browser**

Start the app (`docker compose up --build -d`), open `http://localhost:8000/` in the browser pane at 1920x1080 (dev PINs are 1234). As a kid (for example Brian), open the person view: the "🎨 My theme" button is visible and at least 56px tall. Open the picker: five kid-safe tiles plus "Same as the house", a clearly outlined selection, no holiday themes. Pick Autumn, tap "Use this theme", confirm the toast and that the page re-colors; go Back and confirm `/me` is Autumn; tap Done and confirm the family view is back on the house theme. Repeat as a parent: all themes are listed. If you can, add `is-night` to `<body>` from the console and confirm the dim overlay still covers the page. Wait for a frame render before screenshots. Say plainly in your report what you checked and what you did not. Run `docker compose down` when finished.

- [ ] **Step 6: Lint and commit**

Run: `docker compose run --rm --build web ruff check hub tests config && docker compose run --rm web ruff format --check hub tests config`

```bash
git add hub tests
git commit -m "M16B: theme picker on a person's own view

Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

### Task 3: Parent lock on the People page, docs

**Files:**
- Modify: `hub/parents/views.py`, `hub/parents/urls.py`, `hub/parents/templates/parents/people.html`, `README.md`, `docs/phase2-plan.md`
- Test: `tests/test_person_theme_lock.py`

**Interfaces:**
- Consumes: `parent_required`, `audit_source`, `audit.record`, `Profile.theme_locked`.
- Produces: `POST /parent/people/<slug>/theme-lock` (URL name `parents:theme_lock`) with `locked=1` or `locked=0`; audit actions `profile.theme_lock` and `profile.theme_unlock`. Only kids can be locked.

- [ ] **Step 1: Write the failing tests**

Create `tests/test_person_theme_lock.py`:

```python
"""A parent locks a kid onto the household theme (M16 stage B)."""

import pytest

from hub.audit.models import AuditLog
from hub.profiles.models import Profile

pytestmark = pytest.mark.usefixtures("household", "frozen_now")  # Wed 2026-12-02: winter


def person(slug):
    return Profile.objects.get(slug=slug)


def enter_pin(client, slug, pin="1234"):
    return client.post(f"/kiosk/pin/{slug}", {"pin": pin})


def actions(name):
    return list(AuditLog.objects.filter(action=name))


def test_lock_a_kid(client):
    enter_pin(client, "kathleen")
    r = client.post("/parent/people/brian/theme-lock", {"locked": "1"})
    assert r.status_code == 302 and r["Location"] == "/parent/people"
    assert person("brian").theme_locked is True
    (entry,) = actions("profile.theme_lock")
    assert entry.actor.slug == "kathleen" and "Brian" in entry.summary
    assert entry.target_id == str(person("brian").pk)


def test_unlock_a_kid(client):
    brian = person("brian")
    brian.theme_locked = True
    brian.save()
    enter_pin(client, "scott")
    client.post("/parent/people/brian/theme-lock", {"locked": "0"})
    assert person("brian").theme_locked is False
    assert len(actions("profile.theme_unlock")) == 1


def test_repeating_the_same_lock_is_not_logged_twice(client):
    enter_pin(client, "scott")
    client.post("/parent/people/brian/theme-lock", {"locked": "1"})
    client.post("/parent/people/brian/theme-lock", {"locked": "1"})
    assert len(actions("profile.theme_lock")) == 1


def test_kids_cannot_lock_anyone(client):
    enter_pin(client, "mat")
    r = client.post("/parent/people/brian/theme-lock", {"locked": "1"})
    assert r.status_code == 403
    assert person("brian").theme_locked is False and not actions("profile.theme_lock")


def test_parents_cannot_be_locked(client):
    enter_pin(client, "scott")
    r = client.post("/parent/people/kathleen/theme-lock", {"locked": "1"})
    assert r.status_code == 403
    assert person("kathleen").theme_locked is False


def test_unknown_person_is_a_404(client):
    enter_pin(client, "scott")
    assert client.post("/parent/people/nobody/theme-lock", {"locked": "1"}).status_code == 404


def test_only_posts_are_accepted(client):
    enter_pin(client, "scott")
    assert client.get("/parent/people/brian/theme-lock").status_code == 405


def test_people_page_offers_the_lock_for_kids_only(client):
    brian = person("brian")
    brian.theme_locked = True
    brian.save()
    enter_pin(client, "scott")
    html = client.get("/parent/people").content.decode()
    assert "/parent/people/brian/theme-lock" in html
    assert "Unlock theme" in html and "theme locked" in html
    assert "/parent/people/mat/theme-lock" in html and "Lock theme" in html
    assert "/parent/people/scott/theme-lock" not in html


def test_a_locked_kid_is_back_on_the_house_theme_everywhere(client):
    brian = person("brian")
    brian.theme = "autumn"
    brian.save()
    enter_pin(client, "scott")
    client.post("/parent/people/brian/theme-lock", {"locked": "1"})
    client.post("/kiosk/pin/brian", {"pin": "1234"})
    assert 'data-theme="winter"' in client.get("/me").content.decode()
    assert person("brian").theme == "autumn"  # their choice is kept for when it is unlocked
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `docker compose run --rm --build web pytest tests/test_person_theme_lock.py -q`
Expected: failures (404 for the lock URL).

- [ ] **Step 3: Write the code**

In `hub/parents/urls.py`, after the `people/<slug:slug>/unlock` route add:

```python
    path("people/<slug:slug>/theme-lock", views.theme_lock, name="theme_lock"),
```

In `hub/parents/views.py`, add this view after `unlock` (inside the People section; `HttpResponseForbidden`, `get_object_or_404`, `redirect`, `require_POST`, `audit`, `audit_source`, `parent_required` are already imported):

```python
@require_POST
@parent_required
def theme_lock(request, slug: str):
    """Freeze a kid on the household theme, or let them pick their own again."""
    target = get_object_or_404(Profile, slug=slug, is_active=True)
    if not target.is_kid:
        return HttpResponseForbidden("Only kids' themes can be locked")
    locked = request.POST.get("locked") == "1"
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
```

In `hub/parents/templates/parents/people.html`:

- In the `admin-meta` span, add `{% if p.theme_locked %} · theme locked{% endif %}` right after the existing `{% if p.locked %} · <strong class="is-warn">locked out</strong>{% endif %}`.
- After the existing `{% if p.can_set %} ... {% endif %}` block (still inside the `<li>`), add:

```html
      {% if p.is_kid %}
        <form method="post" action="{% url 'parents:theme_lock' p.slug %}">{% csrf_token %}
          <input type="hidden" name="locked" value="{% if p.theme_locked %}0{% else %}1{% endif %}">
          <button type="submit" class="nav-button">{% if p.theme_locked %}🔓 Unlock theme{% else %}🔒 Lock theme{% endif %}</button>
        </form>
      {% endif %}
```

Docs:
- `README.md`: extend the Themes paragraph with one sentence: everyone can pick their own theme from "🎨 My theme" on their view (kids choose from Default and the seasons, parents from all), it shows only while their view is open, and a parent can lock a kid onto the house theme from Parent tools, People.
- `docs/phase2-plan.md`: add a milestone table row `| 16B | Per-person themes | ... |` after the 16A row (a "My theme" picker on each person's view, kid-friendly list, parent lock, audit; spec link as in 16A; tests: resolution, picker, lock, kiosk session behavior), and update the roadmap **Status** line under "Themes for holidays, events and seasons" to say stages A and B are built (M16A, M16B) and stage C (birthdays and events) follows.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `docker compose run --rm --build web pytest tests/test_person_theme_lock.py -q`
Expected: all pass. Then the full suite: `docker compose run --rm --build web pytest -q`. If an existing People-page test asserts exact markup that the new button changes, update only that assertion and say so in the report.

- [ ] **Step 5: Look at it in a browser**

With the app running (`docker compose up --build -d`), as a parent (PIN 1234) open Parent tools, People at 1920x1080: each kid row has a "🔒 Lock theme" button at least 56px tall, parents have none. Lock Brian, confirm the toast and the "theme locked" note and that the button flips to "🔓 Unlock theme". Then as Brian open "🎨 My theme": it shows the lock message and no tiles. Unlock and confirm the tiles are back. Check Parent tools, Activity shows the lock and unlock entries. Say plainly what you did and did not check. Run `docker compose down` when finished.

- [ ] **Step 6: Lint, final suite, commit**

Run: `docker compose run --rm --build web ruff check hub tests config && docker compose run --rm web ruff format --check hub tests config && docker compose run --rm --build web pytest -q`
Expected: clean, all pass.

```bash
git add hub tests README.md docs/phase2-plan.md
git commit -m "M16B: parent lock for kids' themes, docs

Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

## Self-review notes

- **Spec coverage (stage B):** `Profile.theme` and `theme_locked` (Task 1); picker with big tiles, kid short list (Default and the four seasons), parents see all (Tasks 1 and 2); "Locked by a parent" message and the household theme when locked (Tasks 1 to 3); parent lock from People (Task 3); audit for picking and locking (Tasks 2 and 3); applies only after PIN on that person's view while the family view keeps the household theme (Task 1: `/` ends the session, `for_request` reads the open session without touching it).
- **Decisions to mention in the PR:** personal themes also show on standalone pages (`/week`, `/lists/*`) while that person's session is open, because they share the session; the phone parent pages use the household theme (no kiosk session there); the stored choice is kept while locked so unlocking restores it; the Django admin profile form is unchanged (theme fields are managed from the kiosk and People page only).
- **Not in this plan:** birthdays and events (stage C), per-person themes on phone pages.
- **Names used across tasks:** `Profile.theme/theme_locked`, `registry.Theme.kid_ok`, `registry.choices_for(profile)`, `resolver.personal_theme(profile)`, `resolver.active_theme(today, profile=None)`, `resolver.for_request`, URL names `kiosk:person_theme` and `parents:theme_lock`, audit actions `profile.theme`, `profile.theme_lock`, `profile.theme_unlock`, template `themes/person_theme.html`.
