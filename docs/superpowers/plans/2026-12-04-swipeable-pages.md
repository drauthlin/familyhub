# M15: Swipeable kiosk pages Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the shared kiosk screen a swipeable set of four full-screen pages (Home, Week, Shopping, Notes) with a labeled tab bar.

**Architecture:** `/` becomes a pager shell: a horizontal CSS scroll-snap row of four panels under a fixed tab bar. Each page's markup moves into a reusable panel template that both the shell and the existing standalone page render. Home is rendered inline; Week, Shopping and Notes load through HTMX from one small fragment endpoint. A little vanilla JS (`pager.js`) keeps the active tab, URL hash, idle return to Home and fragment retry in sync.

**Tech Stack:** Django 6.1 templates (with `partialdef`), HTMX 2.0.11 (vendored), vanilla JS, CSS scroll-snap, pytest-django against the mock HA adapter. No new dependencies.

**Spec:** [docs/superpowers/specs/2026-12-04-swipeable-pages-design.md](../specs/2026-12-04-swipeable-pages-design.md)

## Global Constraints

- Stack stays server-rendered Django + HTMX (ADR 0001). No SPA, no new dependency, no new outbound call.
- Kiosk is landscape 1920x1080; touch targets at least 56px; no hover-only or gesture-only interactions (swiping always has a visible tab).
- All HA access goes through the existing adapter (`get_adapter()`); every feature ships with tests that pass against the mock adapter (`HA_MODE=mock`).
- Per-person colors never change; night mode dims over everything and the first touch at night only wakes the screen.
- Same access rule as today on every new endpoint: `@kiosk_device_required`.
- Idle return to Home after 300 seconds; person-view idle limits are unchanged (kids 2 minutes, parents 5).
- Python style: ruff, line length 100 (`ruff check .` and `ruff format --check .` must pass).
- One small PR, branch `m15-swipe-pages`. Do not push or open the PR until Scott asks.
- The Docker image copies the code in (no bind mount), so every test run must rebuild: use `docker compose run --rm --build web pytest ...`.

## File Structure

| File | Responsibility |
|---|---|
| `hub/kiosk/templates/kiosk/_panel_home.html` (create) | Home panel markup (topbar, clock, notes preview, weather, agenda, people row) and its `weather`, `agenda`, `people` partials |
| `hub/kiosk/templates/kiosk/_panel_week.html` (create) | Week panel: the `grid` partial |
| `hub/lists/templates/lists/_panel_shopping.html` (create) | Shopping panel: header plus `list` and `items` partials |
| `hub/lists/templates/lists/_panel_notes.html` (create) | Notes panel: header plus `board` and `cards` partials |
| `hub/kiosk/templates/kiosk/pager.html` (create) | The shell: tab bar, four panels, `#modal`, night overlay |
| `hub/kiosk/templates/kiosk/family.html` (delete in Task 3) | Replaced by `pager.html` + `_panel_home.html` |
| `hub/kiosk/templates/kiosk/week.html`, `lists/shopping.html`, `lists/notes.html` (modify) | Standalone pages become thin wrappers around the panel templates |
| `hub/kiosk/pager.py` (create) | `pager_view` (the shell at `/`) and `panel_view` (lazy fragments) |
| `hub/kiosk/views.py`, `hub/lists/views.py`, `hub/kiosk/urls.py` (modify) | Point partial renders at the panel templates; route `/` to the pager and add the fragment URL |
| `static/js/pager.js` (create) | Active tab, hash sync, keyboard, idle return, fragment retry |
| `static/css/kiosk.css` (modify) | Pager layout, tab bar, panel sizing, slot and failure states |
| `tests/test_pager.py` (create) | Fragment endpoint and shell tests |
| `README.md`, `docs/phase2-plan.md`, the spec (modify) | Docs, and two small spec corrections found while planning |

Note on the service worker: it precaches only `kiosk.css` and a few other assets, not the kiosk JS files, so `pager.js` needs no service-worker change. The spec line saying otherwise is corrected in Task 5.

---

### Task 1: Extract the panels into reusable templates (no behavior change)

The existing test suite is the safety net: it must pass before and after, unchanged. The only visible difference is a `home-link` class on the "← Home" links (used by the pager CSS to hide them).

**Files:**
- Create: `hub/kiosk/templates/kiosk/_panel_home.html`, `hub/kiosk/templates/kiosk/_panel_week.html`, `hub/lists/templates/lists/_panel_shopping.html`, `hub/lists/templates/lists/_panel_notes.html`
- Modify: `hub/kiosk/templates/kiosk/family.html`, `week.html`, `hub/lists/templates/lists/shopping.html`, `notes.html`, `hub/kiosk/views.py`, `hub/lists/views.py`
- Test: `tests/test_pager.py` (new file, one test here)

**Interfaces:**
- Produces: template names `kiosk/_panel_home.html#{weather,agenda,people}`, `kiosk/_panel_week.html#grid`, `lists/_panel_shopping.html#{list,items}`, `lists/_panel_notes.html#{board,cards}`. Each panel template is renderable standalone with the same context its page used before. Later tasks render these.

- [ ] **Step 1: Baseline, the suite is green before touching anything**

Run: `docker compose run --rm --build web pytest -q`
Expected: all tests pass. If anything fails here, stop and tell Scott; the baseline is not clean.

- [ ] **Step 2: Write the failing test for the `home-link` class**

Create `tests/test_pager.py`:

```python
"""Swipeable kiosk pages (milestone 15): panels, fragment endpoint and pager shell."""

import pytest

from hub.integrations import homeassistant
from hub.integrations.ha_mock import MockHomeAssistant

pytestmark = pytest.mark.usefixtures("household")


@pytest.fixture
def kiosk_client(client, frozen_now):
    return client


@pytest.mark.parametrize("path", ["/week", "/lists/shopping", "/lists/notes"])
def test_standalone_pages_mark_their_home_link(kiosk_client, path):
    html = kiosk_client.get(path).content.decode()
    assert 'class="nav-button home-link"' in html
```

- [ ] **Step 3: Run it to verify it fails**

Run: `docker compose run --rm --build web pytest tests/test_pager.py -q`
Expected: 3 FAILED (`assert 'class="nav-button home-link"' in html`).

- [ ] **Step 4: Split the four templates**

Run this from the repo root. Each block moves the markup inside the page's `<main>` (or, for the week page, just the `grid` partial) into a panel file and replaces it with an `{% include %}`.

```bash
python3 - <<'EOF'
import pathlib
import re

def split(page, panel, pattern, include):
    p = pathlib.Path(page)
    s = p.read_text()
    m = re.search(pattern, s, re.S)
    assert m, f"pattern not found in {page}"
    pathlib.Path(panel).write_text(m.group(1).strip("\n") + "\n")
    p.write_text(s[: m.start(1)] + include + s[m.end(1):])

split(
    "hub/kiosk/templates/kiosk/family.html",
    "hub/kiosk/templates/kiosk/_panel_home.html",
    r'<main class="family-view">\n(.*?)\n</main>',
    '  {% include "kiosk/_panel_home.html" %}',
)
split(
    "hub/kiosk/templates/kiosk/week.html",
    "hub/kiosk/templates/kiosk/_panel_week.html",
    r"(\{% partialdef grid inline %\}.*?\{% endpartialdef %\})",
    '{% include "kiosk/_panel_week.html" %}',
)
split(
    "hub/lists/templates/lists/shopping.html",
    "hub/lists/templates/lists/_panel_shopping.html",
    r'<main class="list-view">\n(.*?)\n</main>',
    '  {% include "lists/_panel_shopping.html" %}',
)
split(
    "hub/lists/templates/lists/notes.html",
    "hub/lists/templates/lists/_panel_notes.html",
    r'<main class="list-view">\n(.*?)\n</main>',
    '  {% include "lists/_panel_notes.html" %}',
)
EOF
```

- [ ] **Step 5: Mark the home links and point the partial renders at the panel files**

```bash
sed -i '' "s|class=\"nav-button\" href=\"{% url 'kiosk:family' %}\">← Home|class=\"nav-button home-link\" href=\"{% url 'kiosk:family' %}\">← Home|" \
  hub/kiosk/templates/kiosk/_panel_week.html \
  hub/lists/templates/lists/_panel_shopping.html \
  hub/lists/templates/lists/_panel_notes.html
sed -i '' 's|kiosk/family.html#|kiosk/_panel_home.html#|g; s|kiosk/week.html#grid|kiosk/_panel_week.html#grid|g' hub/kiosk/views.py
sed -i '' 's|lists/shopping.html#|lists/_panel_shopping.html#|g; s|lists/notes.html#|lists/_panel_notes.html#|g' hub/lists/views.py
git diff --stat
grep -n "home-link" hub/kiosk/templates/kiosk/_panel_week.html hub/lists/templates/lists/_panel_shopping.html hub/lists/templates/lists/_panel_notes.html
grep -n "_panel_" hub/kiosk/views.py hub/lists/views.py
```

Expected: `home-link` appears once in each of the three files; `_panel_` appears in both views files (3 in `hub/kiosk/views.py` for `#people`, `#agenda`, `#weather`, plus 1 for `#grid`, and 4 in `hub/lists/views.py`). Note: `sed -i ''` is the macOS form; on Linux use `sed -i`.

- [ ] **Step 6: Run the full suite**

Run: `docker compose run --rm --build web pytest -q`
Expected: everything passes, including the 3 new tests. If an existing test fails, a partial name or include path is wrong; fix the template, do not edit the test.

- [ ] **Step 7: Lint and commit**

```bash
docker compose run --rm --build web ruff check . && docker compose run --rm web ruff format --check .
git add -A
git commit -m "M15: extract kiosk pages into reusable panel templates

No behavior change. Standalone pages now include the panel templates and
their Home links carry a home-link class for the pager to hide.

Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

### Task 2: The lazy panel fragment endpoint

**Files:**
- Create: `hub/kiosk/pager.py`
- Modify: `hub/kiosk/urls.py`
- Test: `tests/test_pager.py`

**Interfaces:**
- Consumes: `_week_context(request)` from `hub.kiosk.views`; `_list_context()` and `_notes_context(request, profile)` from `hub.lists.views`; `base_context()` from `hub.kiosk.context`.
- Produces: URL name `kiosk:panel` at `/kiosk/panel/<name>` for `name` in `week`, `shopping`, `notes` (anything else, including `home`, is a 404). Returns the bare panel fragment (no `<html>`). The notes panel is always rendered read-only (no profile), because the pager is the shared screen.

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_pager.py`:

```python
# --- Fragment endpoint ---------------------------------------------------------


def test_week_panel_is_a_fragment(kiosk_client):
    response = kiosk_client.get("/kiosk/panel/week")
    assert response.status_code == 200
    html = response.content.decode()
    assert "<html" not in html
    assert 'id="week-grid"' in html
    assert "Camp Quest board call" in html


def test_week_panel_honors_the_week_offset(kiosk_client):
    html = kiosk_client.get("/kiosk/panel/week?w=1").content.decode()
    assert "Next week" in html


def test_shopping_panel_is_a_fragment(kiosk_client):
    html = kiosk_client.get("/kiosk/panel/shopping").content.decode()
    assert "<html" not in html
    assert 'id="shopping-list"' in html
    assert "Milk (2 gal)" in html


def test_notes_panel_is_a_fragment(kiosk_client):
    html = kiosk_client.get("/kiosk/panel/notes").content.decode()
    assert "<html" not in html
    assert 'id="notes-board"' in html
    assert "No notes right now." in html


def test_notes_panel_is_read_only_even_after_a_pin(kiosk_client):
    kiosk_client.post("/kiosk/pin/scott", {"pin": "1234"})
    html = kiosk_client.get("/kiosk/panel/notes").content.decode()
    assert "New note from" not in html
    assert "To write a note" in html


@pytest.mark.parametrize("name", ["home", "nope"])
def test_unknown_panels_are_404(kiosk_client, name):
    assert kiosk_client.get(f"/kiosk/panel/{name}").status_code == 404


def test_panels_show_their_offline_fallbacks(kiosk_client, monkeypatch):
    monkeypatch.setattr(homeassistant, "_mock_singleton", MockHomeAssistant(offline=True))
    assert "Calendar is offline" in kiosk_client.get("/kiosk/panel/week").content.decode()
    assert "shopping list is offline" in kiosk_client.get("/kiosk/panel/shopping").content.decode()


@pytest.mark.parametrize("name", ["week", "shopping", "notes"])
def test_panels_need_an_enrolled_screen(client, settings, name):
    settings.KIOSK_REQUIRE_DEVICE = True
    assert client.get(f"/kiosk/panel/{name}").status_code == 403


def test_panel_endpoint_is_get_only(kiosk_client):
    assert kiosk_client.post("/kiosk/panel/week").status_code == 405
```

- [ ] **Step 2: Run them to verify they fail**

Run: `docker compose run --rm --build web pytest tests/test_pager.py -q`
Expected: the new tests FAIL with 404 (route does not exist yet); the 3 Task 1 tests still pass.

- [ ] **Step 3: Write `hub/kiosk/pager.py` (the panel view only for now)**

```python
"""The swipeable kiosk pages (milestone 15): the lazy panel fragments, and below
them the pager shell served at `/`."""

from django.http import Http404
from django.shortcuts import render
from django.views.decorators.http import require_GET

from hub.kiosk.access import kiosk_device_required
from hub.kiosk.context import base_context
from hub.kiosk.views import _week_context
from hub.lists.views import _list_context, _notes_context

# name -> (panel template, context builder). Home is rendered inline by the shell,
# so it is deliberately not here.
PANELS = {
    "week": ("kiosk/_panel_week.html", lambda request: _week_context(request)),
    "shopping": ("lists/_panel_shopping.html", lambda request: _list_context()),
    # The pager is the shared screen, so notes are read-only here (no profile).
    "notes": ("lists/_panel_notes.html", lambda request: _notes_context(request, None)),
}


@require_GET
@kiosk_device_required
def panel_view(request, name):
    """HTMX fragment: one panel's content, loaded when the shell opens."""
    entry = PANELS.get(name)
    if entry is None:
        raise Http404("Unknown panel")
    template, build_context = entry
    return render(request, template, {**base_context(), **build_context(request)})
```

- [ ] **Step 4: Add the route**

In `hub/kiosk/urls.py`, change the import and add the path:

```python
from hub.kiosk import pager, views
```

and, in `urlpatterns`, after the `kiosk/people` line:

```python
    path("kiosk/panel/<slug:name>", pager.panel_view, name="panel"),
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `docker compose run --rm --build web pytest tests/test_pager.py -q`
Expected: all pass.

- [ ] **Step 6: Lint and commit**

```bash
docker compose run --rm --build web ruff check . && docker compose run --rm web ruff format --check .
git add -A
git commit -m "M15: lazy panel fragment endpoint (/kiosk/panel/<name>)

Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

### Task 3: The pager shell at `/`

**Files:**
- Create: `hub/kiosk/templates/kiosk/pager.html`
- Modify: `hub/kiosk/pager.py`, `hub/kiosk/urls.py`, `hub/kiosk/views.py` (remove `family_view` and its now-unused imports)
- Delete: `hub/kiosk/templates/kiosk/family.html`
- Test: `tests/test_pager.py`

**Interfaces:**
- Consumes: `_agenda_context`, `_weather_context`, `_with_balances` from `hub.kiosk.views`; `kiosk/_panel_home.html` from Task 1; URL name `kiosk:panel` from Task 2.
- Produces: URL name `kiosk:family` (`/`) now renders `kiosk/pager.html`. Markup contract for Task 4: the shell has `[data-pager]` (the scrolling row), one `[data-panel="<name>"]` per page, tab links `[data-pager-tab="<name>"]` inside `.pager-tabs`, lazy slots `[data-slot]` with `hx-trigger="load, retry"`, `<body data-idle-seconds="300">`, a single `#modal` and a single `.night-overlay`.

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_pager.py`:

```python
# --- The shell at / -------------------------------------------------------------


def test_shell_has_four_tabs_that_are_plain_links(kiosk_client):
    html = kiosk_client.get("/").content.decode()
    for name, href in [
        ("home", "/"),
        ("week", "/week"),
        ("shopping", "/lists/shopping"),
        ("notes", "/lists/notes"),
    ]:
        assert f'href="{href}" data-pager-tab="{name}"' in html


def test_home_is_inline_and_the_other_panels_load_lazily(kiosk_client):
    html = kiosk_client.get("/").content.decode()
    assert html.count('data-panel="home"') == 1
    assert "Camp Quest board call" in html  # Home's agenda is rendered inline
    assert "Milk (2 gal)" not in html  # Shopping loads lazily
    for name in ("week", "shopping", "notes"):
        assert f'hx-get="/kiosk/panel/{name}"' in html
    assert html.count('hx-trigger="load, retry"') == 3
    assert html.count("data-slot") == 3


def test_shell_keeps_one_modal_one_night_overlay_and_the_pager_script(kiosk_client):
    html = kiosk_client.get("/").content.decode()
    assert html.count('id="modal"') == 1
    assert html.count("data-night-overlay") == 1
    assert "js/pager.js" in html and "js/night.js" in html and "js/pin.js" in html


def test_shell_carries_idle_and_night_settings(kiosk_client):
    html = kiosk_client.get("/").content.decode()
    assert 'data-idle-seconds="300"' in html
    assert 'data-tz="America/New_York"' in html
    assert "data-night-start=" in html


def test_shell_ends_a_person_session(kiosk_client):
    kiosk_client.post("/kiosk/pin/scott", {"pin": "1234"})
    assert kiosk_client.get("/me").status_code == 200
    kiosk_client.get("/")
    assert kiosk_client.get("/me")["Location"] == "/"


def test_shell_needs_an_enrolled_screen(client, settings):
    settings.KIOSK_REQUIRE_DEVICE = True
    assert client.get("/").status_code == 403
```

- [ ] **Step 2: Run them to verify they fail**

Run: `docker compose run --rm --build web pytest tests/test_pager.py -q`
Expected: `test_shell_has_four_tabs...`, `test_home_is_inline...`, `test_shell_keeps_one_modal...` and `test_shell_carries_idle...` FAIL (the old family page has none of this markup). `test_shell_ends_a_person_session` and `test_shell_needs_an_enrolled_screen` may already pass because the old family view behaves the same; that's fine, they are regression guards.

- [ ] **Step 3: Add the shell view to `hub/kiosk/pager.py`**

Replace the imports block at the top of the file and add the view. Final file:

```python
"""The swipeable kiosk pages (milestone 15): the pager shell served at `/` and the
lazy panel fragments it loads."""

from django.http import Http404
from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.http import require_GET

from hub.core import clock
from hub.kiosk.access import end_session, kiosk_device_required
from hub.kiosk.context import base_context, screen_context
from hub.kiosk.views import _agenda_context, _weather_context, _week_context, _with_balances
from hub.lists.models import Note
from hub.lists.views import _list_context, _notes_context
from hub.profiles.models import Profile

PAGER_IDLE_SECONDS = 300  # the pager slides back to Home after this long untouched

# name -> (panel template, context builder). Home is rendered inline by the shell,
# so it is deliberately not here.
PANELS = {
    "week": ("kiosk/_panel_week.html", lambda request: _week_context(request)),
    "shopping": ("lists/_panel_shopping.html", lambda request: _list_context()),
    # The pager is the shared screen, so notes are read-only here (no profile).
    "notes": ("lists/_panel_notes.html", lambda request: _notes_context(request, None)),
}


def _tabs() -> list[dict]:
    """The four pages in swipe order. `url` is the standalone page (no-JS fallback)."""
    return [
        {
            "name": "home",
            "label": "Home",
            "icon": "🏠",
            "css": "family-view",
            "url": reverse("kiosk:family"),
        },
        {
            "name": "week",
            "label": "Week",
            "icon": "📅",
            "css": "week-view",
            "url": reverse("kiosk:week"),
        },
        {
            "name": "shopping",
            "label": "Shopping",
            "icon": "🛒",
            "css": "list-view",
            "url": reverse("lists:shopping"),
        },
        {
            "name": "notes",
            "label": "Notes",
            "icon": "📝",
            "css": "list-view",
            "url": reverse("lists:notes"),
        },
    ]


@require_GET
@kiosk_device_required
def pager_view(request):
    end_session(request)  # the shared screen is always the family view
    now = clock.local_now()
    context = {
        **base_context(),
        **screen_context(now),
        **_agenda_context(now),
        **_weather_context(),
        "profiles": _with_balances(Profile.objects.filter(is_active=True)),
        "preview_notes": Note.objects.preview(now.date()),
        "tabs": _tabs(),
        "pager_idle_seconds": PAGER_IDLE_SECONDS,
    }
    return render(request, "kiosk/pager.html", context)


@require_GET
@kiosk_device_required
def panel_view(request, name):
    """HTMX fragment: one panel's content, loaded when the shell opens."""
    entry = PANELS.get(name)
    if entry is None:
        raise Http404("Unknown panel")
    template, build_context = entry
    return render(request, template, {**base_context(), **build_context(request)})
```

Then run `docker compose run --rm --build web ruff format hub/kiosk/pager.py` to wrap the long `_tabs` lines.

- [ ] **Step 4: Write the shell template**

Create `hub/kiosk/templates/kiosk/pager.html`:

```html
{% extends "base.html" %}
{% load static %}

{% block head %}
  <script src="{% static 'js/clock.js' %}" defer></script>
  <script src="{% static 'js/night.js' %}" defer></script>
  <script src="{% static 'js/pin.js' %}" defer></script>
  <script src="{% static 'js/pager.js' %}" defer></script>
{% endblock %}
{% block body_class %}kiosk pager-body{% if is_night %} is-night{% endif %}{% endblock %}
{% block body_attrs %}data-tz="{{ time_zone }}" data-night-start="{{ night_start }}" data-night-end="{{ night_end }}" data-wake-seconds="{{ wake_seconds }}" data-idle-seconds="{{ pager_idle_seconds }}"{% endblock %}

{% block body %}
<nav class="pager-tabs" aria-label="Pages">
  {% for tab in tabs %}
    <a class="pager-tab{% if forloop.first %} is-active{% endif %}" href="{{ tab.url }}" data-pager-tab="{{ tab.name }}"{% if forloop.first %} aria-current="page"{% endif %}>
      <span class="pager-tab-icon" aria-hidden="true">{{ tab.icon }}</span>{{ tab.label }}
    </a>
  {% endfor %}
</nav>

<div class="pager" data-pager>
  {% for tab in tabs %}
    {% if forloop.first %}
      <section class="panel {{ tab.css }}" id="panel-{{ tab.name }}" data-panel="{{ tab.name }}" aria-label="{{ tab.label }}">
        {% include "kiosk/_panel_home.html" %}
      </section>
    {% else %}
      <section class="panel {{ tab.css }}" id="panel-{{ tab.name }}" data-panel="{{ tab.name }}" aria-label="{{ tab.label }}">
        <div class="panel-slot" data-slot
             hx-get="{% url 'kiosk:panel' tab.name %}" hx-trigger="load, retry" hx-swap="outerHTML">
          <p class="panel-loading">Loading…</p>
        </div>
      </section>
    {% endif %}
  {% endfor %}
</div>

<div id="modal"></div>
<div class="night-overlay" data-night-overlay aria-hidden="true"></div>
{% endblock %}
```

The slot (not the panel section) carries the `hx-*` attributes on purpose: it is replaced by the fragment (`outerHTML`), so the loaded content does not inherit an `hx-swap` it never asked for.

- [ ] **Step 5: Route `/` to the pager and remove the old family page**

In `hub/kiosk/urls.py` change the first route:

```python
    path("", pager.pager_view, name="family"),
```

In `hub/kiosk/views.py` delete the whole `family_view` function (the `@require_GET` / `@kiosk_device_required` decorators and the `# --- Family view ---` comment header stay only if something else uses them; `people_row_partial` below it keeps its own decorators). Then:

```bash
git rm hub/kiosk/templates/kiosk/family.html
docker compose run --rm --build web ruff check . --fix
```

Expected: ruff removes the now-unused `Note` import (and anything else only `family_view` used). Re-run `ruff check .` and confirm it is clean.

- [ ] **Step 6: Run the full suite**

Run: `docker compose run --rm --build web pytest -q`
Expected: everything passes, including all tests in `tests/test_kiosk_views.py` (they assert on `/`, which now renders the Home panel inline) and `tests/test_shopping.py::test_family_view_links_to_shopping` (Home's topbar nav is still in the markup; the pager only hides it with CSS in Task 4).

- [ ] **Step 7: Lint and commit**

```bash
docker compose run --rm --build web ruff check . && docker compose run --rm web ruff format --check .
git add -A
git commit -m "M15: pager shell at / with four panels and a tab bar

Home renders inline; Week, Shopping and Notes load lazily. Styling and the
swipe script come in the next commit.

Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

### Task 4: Pager layout, tab bar and `pager.js`

pytest cannot exercise swiping, scroll-snap or the JS, so this task is verified by hand in a browser (Step 4) and the result is reported honestly in the PR.

**Files:**
- Create: `static/js/pager.js`
- Modify: `static/css/kiosk.css` (append a new section at the end)
- Test: `tests/test_pager.py` (one small guard)

**Interfaces:**
- Consumes: the markup contract from Task 3 (`[data-pager]`, `[data-panel]`, `[data-pager-tab]`, `[data-slot]`, `data-idle-seconds`), existing CSS custom properties (`--panel`, `--muted`, `--accent`, `--text`, `--touch-min`), and the `.home-link` class from Task 1.

- [ ] **Step 1: Write a guard test that the script and styles exist**

Append to `tests/test_pager.py`:

```python
def test_pager_assets_exist():
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent / "static"
    assert "data-pager" in (root / "js" / "pager.js").read_text()
    assert ".pager-tabs" in (root / "css" / "kiosk.css").read_text()
```

Run: `docker compose run --rm --build web pytest tests/test_pager.py::test_pager_assets_exist -q`
Expected: FAIL (`FileNotFoundError` for `pager.js`).

- [ ] **Step 2: Write `static/js/pager.js`**

```js
// Swipeable kiosk pages (milestone 15). The browser does the swiping (CSS
// scroll-snap); this file keeps the tab bar, the URL hash, the idle return to Home
// and the retry button for a panel that failed to load in sync with it.
(function () {
  "use strict";
  const pager = document.querySelector("[data-pager]");
  if (!pager) return;

  const panels = Array.from(pager.querySelectorAll("[data-panel]"));
  const tabs = Array.from(document.querySelectorAll("[data-pager-tab]"));
  const names = panels.map((panel) => panel.dataset.panel);
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
  let current = "home";

  function scrollToPanel(name, smooth) {
    const panel = panels.find((p) => p.dataset.panel === name);
    if (!panel) return;
    pager.scrollTo({
      left: panel.offsetLeft,
      behavior: smooth && !reduceMotion.matches ? "smooth" : "instant",
    });
  }

  function setActive(name) {
    current = name;
    tabs.forEach((tab) => {
      const on = tab.dataset.pagerTab === name;
      tab.classList.toggle("is-active", on);
      if (on) tab.setAttribute("aria-current", "page");
      else tab.removeAttribute("aria-current");
    });
    const hash = name === "home" ? "" : "#" + name;
    if (location.hash !== hash) {
      history.replaceState(null, "", location.pathname + location.search + hash);
    }
  }

  // Tabs are real links (the no-JS fallback); with JS they slide instead.
  tabs.forEach((tab) =>
    tab.addEventListener("click", (event) => {
      event.preventDefault();
      scrollToPanel(tab.dataset.pagerTab, true);
    })
  );

  // Restore the panel from the URL hash (reload, wake from night mode) BEFORE
  // observing, so the observer's first report does not clear the hash.
  const wanted = location.hash.slice(1);
  if (names.includes(wanted)) scrollToPanel(wanted, false);
  window.addEventListener("hashchange", () => {
    const name = location.hash.slice(1);
    scrollToPanel(names.includes(name) ? name : "home", false);
  });

  // The panel mostly in view is the active one, however it got there (swipe, tab, keys).
  const observer = new IntersectionObserver(
    (entries) =>
      entries.forEach((entry) => {
        if (entry.isIntersecting) setActive(entry.target.dataset.panel);
      }),
    { root: pager, threshold: 0.6 }
  );
  panels.forEach((panel) => observer.observe(panel));

  // Left/right arrow keys (handy with a keyboard on a laptop; ignored while typing).
  document.addEventListener("keydown", (event) => {
    if (event.target.closest && event.target.closest("input, textarea, select")) return;
    const i = names.indexOf(current);
    if (event.key === "ArrowRight" && i < names.length - 1) scrollToPanel(names[i + 1], true);
    if (event.key === "ArrowLeft" && i > 0) scrollToPanel(names[i - 1], true);
  });

  // Idle: slide back to Home (no reload) after data-idle-seconds without a touch.
  const idleSeconds = Number(document.body.dataset.idleSeconds || 0);
  let idleTimer = null;
  function resetIdle() {
    clearTimeout(idleTimer);
    if (!idleSeconds) return;
    idleTimer = setTimeout(() => {
      if (current !== "home") scrollToPanel("home", false);
      resetIdle();
    }, idleSeconds * 1000);
  }
  ["pointerdown", "keydown", "wheel"].forEach((type) =>
    document.addEventListener(type, resetIdle, { passive: true })
  );
  document.addEventListener("scroll", resetIdle, { capture: true, passive: true });
  resetIdle();

  // A panel that fails to load shows a retry button; the other panels keep working.
  function failed(event) {
    const slot = event.target;
    if (!slot.matches || !slot.matches("[data-slot]")) return;
    slot.innerHTML =
      '<p class="panel-failed-text">Couldn’t load this page.</p>' +
      '<button type="button" class="nav-button" data-retry>Try again</button>';
  }
  document.addEventListener("htmx:responseError", failed);
  document.addEventListener("htmx:sendError", failed);
  document.addEventListener("click", (event) => {
    const button = event.target.closest("[data-retry]");
    if (!button) return;
    const slot = button.closest("[data-slot]");
    slot.innerHTML = '<p class="panel-loading">Loading…</p>';
    htmx.trigger(slot, "retry");
  });
})();
```

- [ ] **Step 3: Append the pager styles to `static/css/kiosk.css`**

```css
/* --- Swipeable pages (milestone 15) ------------------------------------- */
body.pager-body {
  display: flex;
  flex-direction: column;
  height: 100vh;
}

.pager-tabs {
  flex: none;
  display: flex;
  gap: 14px;
  padding: 10px 48px;
}

.pager-tab {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 14px;
  min-height: 72px; /* at least the 56px touch minimum */
  border-radius: 18px;
  background: var(--panel);
  color: var(--muted);
  font-size: 32px;
  font-weight: 600;
  text-decoration: none;
}

.pager-tab.is-active {
  background: color-mix(in srgb, var(--accent) 22%, var(--panel));
  color: var(--text);
  box-shadow: inset 0 0 0 2px var(--accent);
}

.pager-tab-icon { font-size: 34px; line-height: 1; }

/* The row of panels. The browser does the swiping; each panel is one screen wide. */
.pager {
  flex: 1;
  min-height: 0;
  display: flex;
  overflow-x: auto;
  overflow-y: hidden;
  scroll-snap-type: x mandatory;
  overscroll-behavior-x: contain;
  scrollbar-width: none;
}
.pager::-webkit-scrollbar { display: none; }

/* Beats the standalone-page sizes (100vw x 100vh, centered) of the page classes. */
.pager > .panel {
  flex: 0 0 100%;
  width: 100%;
  height: 100%;
  max-width: none;
  max-height: none;
  margin: 0;
  overflow-y: auto;
  overscroll-behavior-x: contain; /* a vertical scroll never becomes a panel swipe */
  scroll-snap-align: start;
  scroll-snap-stop: always;
}

/* The tabs replace these links in the pager; the standalone pages keep them. */
.pager .home-link,
.pager .topbar-nav { display: none; }

.panel-slot {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 24px;
  height: 100%;
  color: var(--muted);
  font-size: 32px;
}
.panel-loading,
.panel-failed-text { margin: 0; }
.panel-slot .nav-button { min-height: 72px; }
```

- [ ] **Step 4: Run the guard test, then verify by hand in a browser**

Run: `docker compose run --rm --build web pytest tests/test_pager.py -q`
Expected: all pass.

Manual check (needs a browser at 1920x1080, e.g. Chrome with the window set to that size, or the Claude browser pane resized to it):

```bash
docker compose up --build -d
```

Open <http://localhost:8000/> and check each of these; write down what you saw:

1. The tab bar shows 🏠 Home, 📅 Week, 🛒 Shopping, 📝 Notes with Home highlighted, and Home looks like it did before (no Shopping/Week buttons in its top bar).
2. Tap each tab: the panel slides across, the highlight follows, and the URL gets `#week` / `#shopping` / `#notes` (Home clears it).
3. Swipe or click-drag sideways: panels snap one at a time and the highlight follows. Scroll the shopping list vertically: it never turns into a sideways swipe.
4. On Week: prev/next arrows and "This week" work and stay inside the panel. On Shopping: add and check an item. On Notes: the read-only hint shows.
5. Reload on `/#shopping`: it opens on Shopping. Press ← and → on a keyboard: panels switch.
6. Idle: temporarily set `PAGER_IDLE_SECONDS = 10` in `hub/kiosk/pager.py`, rebuild, go to Notes, wait: it returns to Home with the hash cleared. Set it back to 300 afterwards.
7. Failure: in dev tools, block `/kiosk/panel/week` (or stop the `web` service's route) and reload: Week shows "Couldn't load this page" with a Try again button; unblock and tap it: the page loads.
8. Night mode: set `KIOSK_NIGHT_START`/`KIOSK_NIGHT_END` in `.env` to cover the current time, restart, reload: the screen dims over the tab bar too, and the first touch only wakes it.
9. Tap a person on Home: the PIN pad opens (the `#modal` still works), and a correct PIN opens their view.

Then `docker compose down`. If anything in the list fails, fix it before committing; if a step cannot be done (for example no browser is available), say so in the PR instead of claiming it passed.

- [ ] **Step 5: Lint and commit**

```bash
docker compose run --rm --build web ruff check . && docker compose run --rm web ruff format --check .
git add -A
git commit -m "M15: pager layout, tab bar and pager.js

Scroll-snap panels under a labeled tab bar; active tab, URL hash, keyboard,
idle return to Home and fragment retry handled in pager.js.

Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

### Task 5: Docs, spec corrections and final verification

**Files:**
- Modify: `README.md`, `docs/phase2-plan.md`, `docs/superpowers/specs/2026-12-04-swipeable-pages-design.md`

- [ ] **Step 1: Correct two spec lines found while planning**

In the spec's "Night mode, idle, live updates, failures" section, replace the service-worker bullet:

```markdown
- **Service worker:** caches only static files; the new `pager.js` and CSS join that list.
```

with:

```markdown
- **Service worker:** unchanged. It precaches only `kiosk.css` and a few other assets (not the kiosk JS files), so `pager.js` needs no change.
```

In the spec's "Testing" section, replace the last bullet:

```markdown
- Tabs render as plain links without JS; the failure fragment shows the retry button.
```

with:

```markdown
- Tabs render as plain links (the no-JS fallback), and each lazy slot carries `data-slot` and `hx-trigger="load, retry"`. The retry button itself is created by `pager.js`, so it is checked by hand with the swipe feel.
```

- [ ] **Step 2: Update the README kiosk section**

In `README.md`, under the `## Kiosk` heading (after the Chromium command block), add:

```markdown
The kiosk home is a set of swipeable pages: **Home, Week, Shopping and Notes**. Swipe sideways or tap the tabs along the top; the shared screen opens on Home and returns to it after 5 minutes untouched. Each page also keeps its own address (`/week`, `/lists/shopping`, `/lists/notes`) for phones and as the fallback if JavaScript is off. A person's own view (chores, points) is still behind their PIN.
```

- [ ] **Step 3: Mark the milestone in the plan**

In `docs/phase2-plan.md`, add a row to the milestones table after row 14:

```markdown
| 15 | Swipeable kiosk pages | Home, Week, Shopping and Notes as full-screen pages with a tab bar; scroll-snap swiping, URL hash, idle return to Home (spec in `docs/superpowers/specs/2026-12-04-swipeable-pages-design.md`) | shell and lazy panels, read-only notes, device rule, standalone pages unchanged |
```

and in the roadmap section "Customizable screens and swiping between pages", change the first bullet's heading `**Swipe between screens (near term).**` to `**Swipe between screens (built as M15).**`.

- [ ] **Step 4: Final verification**

```bash
docker compose run --rm --build web pytest -q
docker compose run --rm web ruff check .
docker compose run --rm web ruff format --check .
git status --short
```

Expected: all tests pass, ruff is clean, and `git status` shows only the doc files from this task.

- [ ] **Step 5: Commit**

```bash
git add -A
git commit -m "M15: docs and spec corrections

Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
git log --oneline -6
```

- [ ] **Step 6: Hand back to Scott**

Do not push or open the PR yet. Tell Scott what is on `m15-swipe-pages`, the full test result, which of the nine manual checks in Task 4 Step 4 were done and which were not, and ask whether to push and open the PR.
