# M16 Stage A: Household Themes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The kiosk changes its look with the calendar (seasons and eight holidays), a parent can override or preview a theme, and every theme is tested for readability and secular motifs.

**Architecture:** A new `hub.themes` app holds a code-defined theme registry, date rules, and one small `ThemeOverride` row. A resolver picks the active theme (override, then holiday, then season). A lazy context processor puts the result in every template; `base.html` writes one `<style id="theme">` block that overrides the existing CSS variables. A parent-only Themes page sets, clears and previews overrides. A small `theme.js` reloads a kiosk page when its theme changes.

**Tech Stack:** Django 6.1 server-rendered templates, vanilla JS, pytest-django against the mock HA adapter (`HA_MODE=mock`), ruff (line length 100), Docker (image COPYs code, no bind mount, so run tests with `docker compose run --rm --build web pytest -q`).

Spec: [2026-12-05-themes-design.md](../specs/2026-12-05-themes-design.md). This plan covers stage A only (stages B and C get their own plans).

## Global Constraints

- Per-person colors (`--who`) never change with a theme. A theme may only set these variables: `--bg`, `--panel`, `--panel-edge`, `--accent`, `--muted`, `--panel-deep`, `--panel-press`, `--panel-press-2`, `--panel-now`.
- Contrast (WCAG ratio, tested for every theme): main text `#f8fafc` on bg, panel, panel-deep, panel-press, panel-press-2 and panel-now at least **7:1**; muted on bg, panel and panel-deep at least **4.5:1**; accent on bg and on panel at least **3:1**; ink `#04111d` on accent at least **4.5:1**.
- Every motif character must be on the secular allowlist in `tests/test_themes_registry.py`. No crosses, nativity scenes, angels, saints or similar.
- Night mode is unchanged and still dims over any theme. `theme.js` never reloads at night, while a PIN pad is open, or while a form field has focus.
- A bad theme row or a resolver error falls back to the Default theme and logs a warning. The kiosk never goes blank.
- No new dependency and no new outbound call.
- Resolution order in stage A, highest first: manual override, holiday, season. (Personal events and per-person themes come in stages B and C; do not add them.)
- Every change a parent makes is audit-logged through `hub.audit.record` with the parent as actor. Previews are not changes and are not logged.
- ruff: line length 100; selected rules E, F, I, UP, B, DJ, S, SIM. Container `ruff format` does not change host files, so apply formatting by hand and check with `docker compose run --rm --build web ruff check . && docker compose run --rm web ruff format --check .`.
- Commit messages end with: `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`.
- Branch: `m16-themes` (the spec is already committed there).

## File Structure

Create:
- `hub/themes/__init__.py` (empty), `hub/themes/apps.py`: app config, label `themes`.
- `hub/themes/colors.py`: hex parsing, `mix`, `contrast`.
- `hub/themes/registry.py`: `Theme`, `THEMES`, `DEFAULT`, `get`, `INK`, `TEXT`.
- `hub/themes/calendar.py`: `easter`, `thanksgiving`, `season_for`, `holiday_for`, `Window`.
- `hub/themes/models.py`: `ThemeOverride`.
- `hub/themes/migrations/__init__.py` (empty), `hub/themes/migrations/0001_initial.py`.
- `hub/themes/resolver.py`: `Resolved`, `active_theme`, `for_request`, `set_preview`.
- `hub/themes/context.py`: the context processor.
- `hub/themes/views.py`: `/kiosk/theme`.
- `static/js/theme.js`.
- `hub/parents/templates/parents/themes.html`.
- `tests/test_themes_registry.py`, `tests/test_themes_calendar.py`, `tests/test_themes_resolver.py`, `tests/test_themes_render.py`, `tests/test_themes_admin.py`.

Modify:
- `config/settings.py` (INSTALLED_APPS, context processor).
- `templates/base.html` (style block, data attributes, `theme.js`).
- `hub/kiosk/templates/kiosk/_panel_home.html` (motif next to the household name).
- `hub/kiosk/urls.py` (route `kiosk/theme`).
- `static/css/kiosk.css` (variables, replace hard-coded panel colors, theme styles).
- `hub/parents/views.py`, `hub/parents/urls.py`, `hub/parents/forms.py` (Themes page).
- `README.md`, `docs/phase2-plan.md`.

---

### Task 1: Registry, colors and the readability tests

**Files:**
- Create: `hub/themes/__init__.py`, `hub/themes/apps.py`, `hub/themes/colors.py`, `hub/themes/registry.py`
- Modify: `config/settings.py` (INSTALLED_APPS)
- Test: `tests/test_themes_registry.py`

**Interfaces:**
- Produces:
  - `hub.themes.colors.mix(a: str, b: str, amount: float) -> str`, `contrast(a: str, b: str) -> float` (hex strings like `"#0b1626"`).
  - `hub.themes.registry.Theme` (frozen dataclass): fields `slug, name, kind, motif, bg, panel, edge, accent, muted`; properties `variables -> dict[str, str]`, `css -> str`, `swatch -> tuple[str, str, str]`.
  - `registry.THEMES: dict[str, Theme]` (ordered), `registry.DEFAULT: Theme`, `registry.get(slug: str) -> Theme | None`, `registry.TEXT = "#f8fafc"`, `registry.INK = "#04111d"`.

- [ ] **Step 1: Write the failing tests**

Create `tests/test_themes_registry.py`:

```python
"""Theme registry: every palette must be readable and every motif secular (M16 spec)."""

import re

import pytest

from hub.themes import registry
from hub.themes.colors import contrast, mix
from hub.themes.registry import INK, TEXT, THEMES

PAINTED = [t for t in THEMES.values() if t.bg]
ALLOWED_VARIABLES = {
    "--bg",
    "--panel",
    "--panel-edge",
    "--accent",
    "--muted",
    "--panel-deep",
    "--panel-press",
    "--panel-press-2",
    "--panel-now",
}
SURFACES = ["--bg", "--panel", "--panel-deep", "--panel-press", "--panel-press-2", "--panel-now"]
# Secular motifs only. Adding a character here is a deliberate decision.
ALLOWED_MOTIF = set("❄☀🍂🌷🎆💝🍀🐰🥚🎃🦇🦃🥧🎄🎁⛄")


def test_colors_helpers():
    assert contrast("#000000", "#ffffff") == pytest.approx(21.0)
    assert mix("#000000", "#ffffff", 0.5) == "#808080"
    assert mix("#102030", "#102030", 0.3) == "#102030"


def test_expected_themes_exist():
    assert list(THEMES) == [
        "default",
        "winter",
        "spring",
        "summer",
        "autumn",
        "new_year",
        "valentines",
        "st_patricks",
        "easter",
        "fourth_of_july",
        "halloween",
        "thanksgiving",
        "christmas",
    ]
    assert registry.DEFAULT is THEMES["default"]
    assert registry.get("halloween") is THEMES["halloween"]
    assert registry.get("nope") is None


def test_default_theme_changes_nothing():
    assert registry.DEFAULT.variables == {}
    assert registry.DEFAULT.css == ""
    assert registry.DEFAULT.swatch == ("#0b1220", "#131c2e", "#38bdf8")


def test_css_block_format():
    css = THEMES["winter"].css
    assert css.startswith(":root{--bg:#0b1626;--panel:#122238;")
    assert css.endswith(";}")
    assert "\n" not in css


@pytest.mark.parametrize("theme", PAINTED, ids=lambda t: t.slug)
def test_main_text_is_readable_on_every_surface(theme):
    for name in SURFACES:
        assert contrast(TEXT, theme.variables[name]) >= 7, name


@pytest.mark.parametrize("theme", PAINTED, ids=lambda t: t.slug)
def test_muted_text_and_accent_are_readable(theme):
    v = theme.variables
    for name in ("--bg", "--panel", "--panel-deep"):
        assert contrast(v["--muted"], v[name]) >= 4.5, name
    for name in ("--bg", "--panel"):
        assert contrast(v["--accent"], v[name]) >= 3, name
    assert contrast(INK, v["--accent"]) >= 4.5


@pytest.mark.parametrize("theme", PAINTED, ids=lambda t: t.slug)
def test_themes_set_only_the_allowed_variables(theme):
    assert set(theme.variables) == ALLOWED_VARIABLES  # never --who, --text or --warn
    for value in theme.variables.values():
        assert re.fullmatch(r"#[0-9a-f]{6}", value)


@pytest.mark.parametrize("theme", THEMES.values(), ids=lambda t: t.slug)
def test_motifs_are_secular(theme):
    characters = {c for c in theme.motif if c != "️"}
    assert characters <= ALLOWED_MOTIF, characters - ALLOWED_MOTIF


def test_every_theme_has_a_kind_and_name():
    for slug, theme in THEMES.items():
        assert theme.slug == slug
        assert theme.name
        assert theme.kind in {"default", "season", "holiday"}
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `docker compose run --rm --build web pytest tests/test_themes_registry.py -q`
Expected: collection error `ModuleNotFoundError: No module named 'hub.themes'`.

- [ ] **Step 3: Write the code**

Create empty `hub/themes/__init__.py`.

Create `hub/themes/apps.py`:

```python
from django.apps import AppConfig


class ThemesConfig(AppConfig):
    name = "hub.themes"
    label = "themes"
    default_auto_field = "django.db.models.BigAutoField"
```

Create `hub/themes/colors.py`:

```python
"""Small color helpers (hex strings in, hex strings or numbers out). No dependency."""

from __future__ import annotations


def to_rgb(color: str) -> tuple[int, int, int]:
    value = color.lstrip("#")
    return int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16)


def to_hex(rgb: tuple[float, float, float]) -> str:
    return "#" + "".join(f"{round(channel):02x}" for channel in rgb)


def mix(a: str, b: str, amount: float) -> str:
    """`amount` of the way from color a to color b (0 gives a, 1 gives b)."""
    first, second = to_rgb(a), to_rgb(b)
    return to_hex(tuple(x + (y - x) * amount for x, y in zip(first, second, strict=True)))


def luminance(color: str) -> float:
    def channel(value: int) -> float:
        c = value / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = to_rgb(color)
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def contrast(a: str, b: str) -> float:
    """WCAG contrast ratio, 1 to 21."""
    high, low = sorted((luminance(a), luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)
```

Create `hub/themes/registry.py`:

```python
"""The built-in themes (M16). A theme is a name, five base colors and a small motif.

The four other surface colors are derived from the base colors, so a palette only
has to get five choices right (and tests/test_themes_registry.py checks them).
Per-person colors (--who) are never part of a theme.
"""

from __future__ import annotations

from dataclasses import dataclass

from hub.themes.colors import mix

TEXT = "#f8fafc"  # kiosk.css --text; themes never change it
INK = "#04111d"  # the dark text kiosk.css puts on accent-colored buttons
DEFAULT_SWATCH = ("#0b1220", "#131c2e", "#38bdf8")  # kiosk.css :root, for the admin tile


@dataclass(frozen=True)
class Theme:
    slug: str
    name: str
    kind: str  # "default" | "season" | "holiday"
    motif: str = ""
    bg: str = ""
    panel: str = ""
    edge: str = ""
    accent: str = ""
    muted: str = ""

    @property
    def variables(self) -> dict[str, str]:
        if not self.bg:
            return {}
        return {
            "--bg": self.bg,
            "--panel": self.panel,
            "--panel-edge": self.edge,
            "--accent": self.accent,
            "--muted": self.muted,
            "--panel-deep": mix(self.bg, self.panel, 0.5),
            "--panel-press": mix(self.panel, TEXT, 0.08),
            "--panel-press-2": mix(self.panel, TEXT, 0.15),
            "--panel-now": mix(self.panel, self.accent, 0.18),
        }

    @property
    def css(self) -> str:
        """One `:root{...}` rule, or "" for the Default theme (kiosk.css already is it)."""
        if not self.bg:
            return ""
        return ":root{" + ";".join(f"{k}:{v}" for k, v in self.variables.items()) + ";}"

    @property
    def swatch(self) -> tuple[str, str, str]:
        """(background, panel, accent) for the little preview in the admin."""
        return (self.bg, self.panel, self.accent) if self.bg else DEFAULT_SWATCH


def _build() -> dict[str, Theme]:
    themes = [
        Theme("default", "Default", "default"),
        Theme("winter", "Winter", "season", "❄️",
              "#0b1626", "#122238", "#25405f", "#7dd3fc", "#9fb3c8"),
        Theme("spring", "Spring", "season", "🌷",
              "#0d1a14", "#132a1f", "#27503a", "#86efac", "#a3bfae"),
        Theme("summer", "Summer", "season", "☀️",
              "#1a1405", "#2a2008", "#554215", "#fcd34d", "#c4b48a"),
        Theme("autumn", "Autumn", "season", "🍂",
              "#1c0f08", "#2e1a0e", "#5c3519", "#fb923c", "#c9a98e"),
        Theme("new_year", "New Year", "holiday", "🎆",
              "#0a0a1f", "#14142e", "#2f2f66", "#fbbf24", "#a5a5cc"),
        Theme("valentines", "Valentine's Day", "holiday", "💝",
              "#1f0a14", "#321221", "#63243f", "#f9a8d4", "#d0a3b8"),
        Theme("st_patricks", "St. Patrick's Day", "holiday", "🍀",
              "#07170c", "#0e2a15", "#1d5a2c", "#4ade80", "#9fc6a9"),
        Theme("easter", "Easter", "holiday", "🐰🥚🌷",
              "#17122a", "#241c40", "#463a7a", "#f0abfc", "#b8aedc"),
        Theme("fourth_of_july", "Fourth of July", "holiday", "🎆",
              "#0a1230", "#13204a", "#2a428f", "#f87171", "#a9b6dc"),
        Theme("halloween", "Halloween", "holiday", "🎃🦇",
              "#120a1a", "#1e1229", "#43275c", "#fb923c", "#bba3cc"),
        Theme("thanksgiving", "Thanksgiving", "holiday", "🦃🥧",
              "#1a0f06", "#2b1a0b", "#5a3a17", "#f59e0b", "#c7ad8c"),
        Theme("christmas", "Christmas", "holiday", "🎄🎁",
              "#0c1a10", "#142a1a", "#7f1d1d", "#fca5a5", "#a8c4ae"),
    ]
    return {t.slug: t for t in themes}


THEMES: dict[str, Theme] = _build()
DEFAULT: Theme = THEMES["default"]


def get(slug: str) -> Theme | None:
    return THEMES.get(slug)
```

Note on formatting: `ruff format` would reflow the `Theme(...)` calls one argument per line. Write them in that style so `ruff format --check` passes (long but mechanical), or run `ruff format hub/themes/registry.py` on the host if ruff is installed (`uvx ruff format hub/themes/registry.py`).

In `config/settings.py`, add `"hub.themes",` to `INSTALLED_APPS` right after `"hub.profiles",`.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `docker compose run --rm --build web pytest tests/test_themes_registry.py -q`
Expected: all pass. If a contrast test fails, the palette in this plan was validated, so first check the hex values were typed exactly.

- [ ] **Step 5: Lint and commit**

Run: `docker compose run --rm --build web ruff check . && docker compose run --rm web ruff format --check .`
Expected: clean.

```bash
git add hub/themes config/settings.py tests/test_themes_registry.py
git commit -m "M16A: theme registry, color helpers and readability tests

Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

### Task 2: Date rules (seasons and holidays)

**Files:**
- Create: `hub/themes/calendar.py`
- Test: `tests/test_themes_calendar.py`

**Interfaces:**
- Consumes: `hub.themes.registry.THEMES` (slugs only, in the consistency test).
- Produces:
  - `calendar.easter(year: int) -> date`, `calendar.thanksgiving(year: int) -> date`.
  - `calendar.season_for(day: date) -> str` (a season theme slug: `winter`, `spring`, `summer`, `autumn`).
  - `calendar.Window` (frozen dataclass): `slug, name, start, end`; property `label` (e.g. `"Halloween (Oct 25-31)"`, with an en dash).
  - `calendar.holiday_for(day: date) -> Window | None`.
  - `calendar.holiday_windows(year: int) -> list[Window]` (in precedence order).

- [ ] **Step 1: Write the failing tests**

Create `tests/test_themes_calendar.py`:

```python
"""Season and holiday date rules (M16)."""

from datetime import date

import pytest

from hub.themes import calendar as cal
from hub.themes.registry import THEMES


@pytest.mark.parametrize(
    ("year", "expected"),
    [
        (2008, date(2008, 3, 23)),
        (2024, date(2024, 3, 31)),
        (2025, date(2025, 4, 20)),
        (2026, date(2026, 4, 5)),
        (2027, date(2027, 3, 28)),
        (2038, date(2038, 4, 25)),
    ],
)
def test_easter(year, expected):
    assert cal.easter(year) == expected


@pytest.mark.parametrize(
    ("year", "expected"),
    [
        (2024, date(2024, 11, 28)),
        (2025, date(2025, 11, 27)),
        (2026, date(2026, 11, 26)),
        (2027, date(2027, 11, 25)),
    ],
)
def test_thanksgiving(year, expected):
    assert cal.thanksgiving(year) == expected


@pytest.mark.parametrize(
    ("day", "season"),
    [
        (date(2026, 11, 30), "autumn"),
        (date(2026, 12, 1), "winter"),
        (date(2027, 2, 28), "winter"),
        (date(2028, 2, 29), "winter"),
        (date(2027, 3, 1), "spring"),
        (date(2027, 5, 31), "spring"),
        (date(2027, 6, 1), "summer"),
        (date(2027, 8, 31), "summer"),
        (date(2027, 9, 1), "autumn"),
    ],
)
def test_season_for(day, season):
    assert cal.season_for(day) == season


@pytest.mark.parametrize(
    ("day", "slug"),
    [
        (date(2026, 10, 24), None),
        (date(2026, 10, 25), "halloween"),
        (date(2026, 10, 31), "halloween"),
        (date(2026, 11, 1), None),
        (date(2026, 11, 21), None),
        (date(2026, 11, 22), "thanksgiving"),  # Sunday before Thursday Nov 26
        (date(2026, 11, 27), "thanksgiving"),  # the Friday after
        (date(2026, 11, 28), None),
        (date(2026, 12, 17), None),
        (date(2026, 12, 18), "christmas"),
        (date(2026, 12, 26), "christmas"),
        (date(2026, 12, 27), None),
        (date(2026, 12, 30), None),
        (date(2026, 12, 31), "new_year"),
        (date(2027, 1, 1), "new_year"),
        (date(2027, 1, 2), "new_year"),
        (date(2027, 1, 3), None),
        (date(2027, 2, 6), None),
        (date(2027, 2, 7), "valentines"),
        (date(2027, 2, 14), "valentines"),
        (date(2027, 2, 15), None),
        (date(2027, 3, 9), None),
        (date(2027, 3, 10), "st_patricks"),
        (date(2027, 3, 17), "st_patricks"),
        (date(2026, 3, 29), None),  # Easter 2026 is Apr 5; its week starts Mar 30
        (date(2026, 3, 30), "easter"),
        (date(2026, 4, 5), "easter"),
        (date(2026, 4, 6), None),
        (date(2027, 6, 29), None),
        (date(2027, 6, 30), "fourth_of_july"),
        (date(2027, 7, 5), "fourth_of_july"),
        (date(2027, 7, 6), None),
    ],
)
def test_holiday_windows(day, slug):
    window = cal.holiday_for(day)
    assert (window.slug if window else None) == slug


def test_overlap_goes_to_the_earlier_holiday():
    # Easter 2008 is Mar 23, so its week (Mar 17-23) overlaps St. Patrick's Day (Mar 10-17).
    assert cal.holiday_for(date(2008, 3, 17)).slug == "st_patricks"
    assert cal.holiday_for(date(2008, 3, 18)).slug == "easter"


def test_label_reads_well():
    window = cal.holiday_for(date(2026, 10, 28))
    assert window.label == "Halloween (Oct 25–31)"


def test_every_window_is_a_real_holiday_theme():
    for window in cal.holiday_windows(2026):
        assert THEMES[window.slug].kind == "holiday"
        assert window.name == THEMES[window.slug].name
    for slug in ("winter", "spring", "summer", "autumn"):
        assert THEMES[slug].kind == "season"
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `docker compose run --rm --build web pytest tests/test_themes_calendar.py -q`
Expected: `ImportError` (`hub.themes.calendar` missing).

- [ ] **Step 3: Write the code**

Create `hub/themes/calendar.py`:

```python
"""Which season or holiday a date falls in (M16). Pure functions, no database."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from hub.themes.registry import THEMES


def easter(year: int) -> date:
    """Western Easter Sunday (the anonymous Gregorian algorithm)."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    ell = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * ell) // 451
    month = (h + ell - 7 * m + 114) // 31
    day = (h + ell - 7 * m + 114) % 31 + 1
    return date(year, month, day)


def thanksgiving(year: int) -> date:
    """The fourth Thursday of November (US)."""
    first = date(year, 11, 1)
    first_thursday = 1 + (3 - first.weekday()) % 7
    return date(year, 11, first_thursday + 21)


def season_for(day: date) -> str:
    """Meteorological seasons: the slug of a season theme."""
    if day.month in (12, 1, 2):
        return "winter"
    if day.month in (3, 4, 5):
        return "spring"
    if day.month in (6, 7, 8):
        return "summer"
    return "autumn"


@dataclass(frozen=True)
class Window:
    slug: str
    name: str
    start: date
    end: date

    @property
    def label(self) -> str:
        def part(d: date) -> str:
            return f"{d:%b} {d.day}"

        if self.start.month == self.end.month:
            span = f"{part(self.start)}–{self.end.day}"
        else:
            span = f"{part(self.start)}–{part(self.end)}"
        return f"{self.name} ({span})"


def _window(slug: str, start: date, end: date) -> Window:
    return Window(slug, THEMES[slug].name, start, end)


def holiday_windows(year: int) -> list[Window]:
    """This year's windows, in precedence order (earlier wins an overlap).

    The New Year window runs from Dec 31 of the year before into Jan 2 of `year`.
    """
    easter_day = easter(year)
    thanks = thanksgiving(year)
    return [
        _window("new_year", date(year - 1, 12, 31), date(year, 1, 2)),
        _window("valentines", date(year, 2, 7), date(year, 2, 14)),
        _window("st_patricks", date(year, 3, 10), date(year, 3, 17)),
        _window("easter", easter_day - timedelta(days=6), easter_day),
        _window("fourth_of_july", date(year, 6, 30), date(year, 7, 5)),
        _window("halloween", date(year, 10, 25), date(year, 10, 31)),
        _window("thanksgiving", thanks - timedelta(days=4), thanks + timedelta(days=1)),
        _window("christmas", date(year, 12, 18), date(year, 12, 26)),
    ]


def holiday_for(day: date) -> Window | None:
    # Next year's list matters only for Dec 31, which opens next year's New Year window.
    for year in (day.year, day.year + 1):
        for window in holiday_windows(year):
            if window.start <= day <= window.end:
                return window
    return None
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `docker compose run --rm --build web pytest tests/test_themes_calendar.py -q`
Expected: all pass.

- [ ] **Step 5: Lint and commit**

Run: `docker compose run --rm --build web ruff check . && docker compose run --rm web ruff format --check .`

```bash
git add hub/themes/calendar.py tests/test_themes_calendar.py
git commit -m "M16A: season and holiday date rules

Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

### Task 3: Override model and the resolver

**Files:**
- Create: `hub/themes/models.py`, `hub/themes/migrations/__init__.py` (empty), `hub/themes/migrations/0001_initial.py`, `hub/themes/resolver.py`
- Test: `tests/test_themes_resolver.py`

**Interfaces:**
- Consumes: `registry.get`, `registry.DEFAULT`, `calendar.holiday_for`, `calendar.season_for`, `hub.core.clock`.
- Produces:
  - `ThemeOverride` model (always the single row with `pk=1`): fields `slug, ends_on, set_by, updated_at`; `is_active_on(day) -> bool`; classmethods `ThemeOverride.current() -> ThemeOverride | None`, `ThemeOverride.set(slug, ends_on, by) -> ThemeOverride`, `ThemeOverride.clear() -> bool` (True if a row was removed).
  - `resolver.Resolved` (frozen dataclass): `theme: Theme`, `reason: str`, `source: str` (`"override" | "holiday" | "season" | "preview" | "default"`), `preview_seconds: int = 0`.
  - `resolver.active_theme(today: date) -> Resolved`.
  - `resolver.set_preview(request, slug: str) -> None` (raises `ValueError` for an unknown slug), `resolver.PREVIEW_SECONDS = 30`.
  - `resolver.for_request(request) -> Resolved` (a live preview first, otherwise `active_theme(local today)`).

- [ ] **Step 1: Write the failing tests**

Create `tests/test_themes_resolver.py`:

```python
"""Override row and theme resolution (M16)."""

import logging
from datetime import date, datetime
from types import SimpleNamespace

import pytest
from django.core.management import call_command

from hub.themes import registry, resolver
from hub.themes.models import ThemeOverride

from .conftest import NY

pytestmark = pytest.mark.django_db

DEC_2 = date(2026, 12, 2)  # winter, no holiday
OCT_28 = date(2026, 10, 28)  # Halloween window


def test_season_is_the_fallback():
    result = resolver.active_theme(DEC_2)
    assert result.theme.slug == "winter"
    assert result.source == "season"
    assert result.reason == "Season: Winter"


def test_holiday_beats_season():
    result = resolver.active_theme(OCT_28)
    assert result.theme.slug == "halloween"
    assert result.source == "holiday"
    assert result.reason == "Holiday: Halloween (Oct 25–31)"


def test_override_beats_holiday():
    ThemeOverride.set("christmas", None, by="Scott")
    result = resolver.active_theme(OCT_28)
    assert result.theme.slug == "christmas"
    assert result.source == "override"
    assert result.reason == "Manual override (until cleared)"


def test_override_with_end_date():
    ThemeOverride.set("summer", date(2026, 10, 30), by="Scott")
    assert resolver.active_theme(date(2026, 10, 30)).theme.slug == "summer"  # last day counts
    assert resolver.active_theme(date(2026, 10, 31)).theme.slug == "halloween"
    result = resolver.active_theme(OCT_28)
    assert result.reason == "Manual override until Oct 30"


def test_override_can_force_the_default_look():
    ThemeOverride.set("default", None, by="Scott")
    assert resolver.active_theme(OCT_28).theme is registry.DEFAULT


def test_unknown_override_slug_is_ignored():
    ThemeOverride.objects.create(pk=1, slug="removed-theme")
    assert resolver.active_theme(OCT_28).theme.slug == "halloween"


def test_set_replaces_and_clear_removes():
    ThemeOverride.set("winter", None, by="Scott")
    ThemeOverride.set("spring", date(2027, 1, 1), by="Kathleen")
    assert ThemeOverride.objects.count() == 1
    row = ThemeOverride.current()
    assert (row.slug, row.ends_on, row.set_by) == ("spring", date(2027, 1, 1), "Kathleen")
    assert ThemeOverride.clear() is True
    assert ThemeOverride.current() is None
    assert ThemeOverride.clear() is False


def test_errors_fall_back_to_default(monkeypatch, caplog):
    def boom(today):
        raise RuntimeError("database is on fire")

    monkeypatch.setattr(resolver, "_resolve", boom)
    with caplog.at_level(logging.WARNING):
        result = resolver.active_theme(DEC_2)
    assert result.theme is registry.DEFAULT
    assert result.source == "default"
    assert "Theme resolution failed" in caplog.text


# --- Preview ---------------------------------------------------------------------------


def make_request():
    return SimpleNamespace(session={})


def test_preview_shows_for_thirty_seconds(monkeypatch, frozen_now):
    request = make_request()
    resolver.set_preview(request, "easter")
    result = resolver.for_request(request)
    assert (result.theme.slug, result.source) == ("easter", "preview")
    assert result.preview_seconds == resolver.PREVIEW_SECONDS == 30

    later = datetime(2026, 12, 2, 10, 30, 12, tzinfo=NY)
    monkeypatch.setattr("hub.core.clock.now", lambda: later)
    assert resolver.for_request(request).preview_seconds == 18

    after = datetime(2026, 12, 2, 10, 30, 31, tzinfo=NY)
    monkeypatch.setattr("hub.core.clock.now", lambda: after)
    result = resolver.for_request(request)
    assert result.theme.slug == "winter" and result.source == "season"
    assert "theme_preview" not in request.session


def test_preview_rejects_unknown_themes():
    with pytest.raises(ValueError, match="nope"):
        resolver.set_preview(make_request(), "nope")


def test_for_request_without_a_session(frozen_now):
    result = resolver.for_request(SimpleNamespace())
    assert result.theme.slug == "winter"


def test_migrations_are_up_to_date():
    # Fails (SystemExit) if a model change has no migration.
    call_command("makemigrations", "--check", "--dry-run", verbosity=0)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `docker compose run --rm --build web pytest tests/test_themes_resolver.py -q`
Expected: `ImportError` (`hub.themes.models` / `resolver` missing).

- [ ] **Step 3: Write the code**

Create empty `hub/themes/migrations/__init__.py`.

Create `hub/themes/models.py`:

```python
from __future__ import annotations

from datetime import date

from django.db import models


class ThemeOverride(models.Model):
    """The household's manual theme choice. Always the one row with pk=1."""

    slug = models.CharField(max_length=40)
    ends_on = models.DateField(null=True, blank=True, help_text="Last day it applies.")
    set_by = models.CharField(max_length=150, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        until = f" until {self.ends_on}" if self.ends_on else ""
        return f"Theme override: {self.slug}{until}"

    def is_active_on(self, day: date) -> bool:
        return self.ends_on is None or day <= self.ends_on

    @classmethod
    def current(cls) -> ThemeOverride | None:
        return cls.objects.filter(pk=1).first()

    @classmethod
    def set(cls, slug: str, ends_on: date | None, by: str) -> ThemeOverride:
        row, _ = cls.objects.update_or_create(
            pk=1, defaults={"slug": slug, "ends_on": ends_on, "set_by": by}
        )
        return row

    @classmethod
    def clear(cls) -> bool:
        deleted, _ = cls.objects.filter(pk=1).delete()
        return bool(deleted)
```

Create `hub/themes/migrations/0001_initial.py` (written by hand; the container cannot write to the host):

```python
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name="ThemeOverride",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                ("slug", models.CharField(max_length=40)),
                (
                    "ends_on",
                    models.DateField(blank=True, help_text="Last day it applies.", null=True),
                ),
                ("set_by", models.CharField(blank=True, max_length=150)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
        ),
    ]
```

Create `hub/themes/resolver.py`:

```python
"""Pick the theme to show (M16): manual override, then holiday, then season."""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from datetime import date

from hub.core import clock
from hub.themes import calendar, registry
from hub.themes.models import ThemeOverride
from hub.themes.registry import Theme

log = logging.getLogger(__name__)

PREVIEW_KEY = "theme_preview"
PREVIEW_SECONDS = 30


@dataclass(frozen=True)
class Resolved:
    theme: Theme
    reason: str
    source: str  # "override" | "holiday" | "season" | "preview" | "default"
    preview_seconds: int = 0


def _until(day: date) -> str:
    return f"{day:%b} {day.day}"


def _resolve(today: date) -> Resolved:
    override = ThemeOverride.current()
    if override is not None and override.is_active_on(today):
        theme = registry.get(override.slug)
        if theme is not None:
            when = f"until {_until(override.ends_on)}" if override.ends_on else "(until cleared)"
            return Resolved(theme, f"Manual override {when}", "override")
    window = calendar.holiday_for(today)
    if window is not None:
        theme = registry.get(window.slug)
        if theme is not None:
            return Resolved(theme, f"Holiday: {window.label}", "holiday")
    theme = registry.get(calendar.season_for(today)) or registry.DEFAULT
    return Resolved(theme, f"Season: {theme.name}", "season")


def active_theme(today: date) -> Resolved:
    """The household theme for `today`. Never raises: any error means the Default look."""
    try:
        return _resolve(today)
    except Exception:
        log.warning("Theme resolution failed; using the Default theme", exc_info=True)
        return Resolved(registry.DEFAULT, "Default look (theme error)", "default")


# --- Preview: a parent tries a theme for a few seconds ---------------------------------


def set_preview(request, slug: str) -> None:
    if registry.get(slug) is None:
        raise ValueError(f"Unknown theme: {slug}")
    request.session[PREVIEW_KEY] = {
        "slug": slug,
        "until": clock.now().timestamp() + PREVIEW_SECONDS,
    }


def _preview(request) -> Resolved | None:
    data = request.session.get(PREVIEW_KEY)
    if not data:
        return None
    remaining = data.get("until", 0) - clock.now().timestamp()
    theme = registry.get(data.get("slug", ""))
    if remaining <= 0 or theme is None:
        request.session.pop(PREVIEW_KEY, None)
        return None
    return Resolved(theme, "Preview (goes back shortly)", "preview", math.ceil(remaining))


def for_request(request) -> Resolved:
    """What this browser should show now: a live preview first, else the household theme."""
    try:
        if getattr(request, "session", None) is not None:
            preview = _preview(request)
            if preview is not None:
                return preview
    except Exception:
        log.warning("Theme preview failed; ignoring it", exc_info=True)
    return active_theme(clock.local_now().date())
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `docker compose run --rm --build web pytest tests/test_themes_resolver.py -q`
Expected: all pass. (`test_migrations_are_up_to_date` proves the hand-written migration matches the model; if it fails, fix the migration, not the model.)

- [ ] **Step 5: Lint and commit**

Run: `docker compose run --rm --build web ruff check . && docker compose run --rm web ruff format --check .`

```bash
git add hub/themes tests/test_themes_resolver.py
git commit -m "M16A: ThemeOverride model and theme resolver with preview

Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

### Task 4: Render themes on the kiosk

**Files:**
- Create: `hub/themes/context.py`, `hub/themes/views.py`, `static/js/theme.js`
- Modify: `config/settings.py` (context processor), `templates/base.html`, `hub/kiosk/templates/kiosk/_panel_home.html`, `hub/kiosk/urls.py`, `static/css/kiosk.css`
- Test: `tests/test_themes_render.py`

**Interfaces:**
- Consumes: `resolver.for_request`, `Theme.css`, `Theme.slug`, `Theme.motif`, `kiosk_device_required` from `hub.kiosk.access`.
- Produces:
  - Context variable `theme_info` (a lazy `Resolved`) in every template rendered with a request.
  - `GET /kiosk/theme` (URL name `kiosk:theme`): `{"theme": "<slug>"}`, no-store, same device rule as other kiosk pages.
  - Body attributes `data-theme`, `data-theme-url`, and (only during a preview) `data-theme-preview-seconds`.
  - New CSS variables `--panel-deep`, `--panel-press`, `--panel-press-2`, `--panel-now` in `:root` of `kiosk.css`, with the old hard-coded colors replaced by them.

- [ ] **Step 1: Write the failing tests**

Create `tests/test_themes_render.py`:

```python
"""Themes on the screen: style block, attributes, endpoint, CSS wiring (M16)."""

import re
from datetime import datetime
from pathlib import Path

import pytest

from hub.themes.models import ThemeOverride

from .conftest import NY

pytestmark = pytest.mark.usefixtures("household")

CSS = Path("static/css/kiosk.css").read_text()


def at(monkeypatch, year, month, day, hour=10):
    moment = datetime(year, month, day, hour, 0, tzinfo=NY)
    monkeypatch.setattr("hub.core.clock.now", lambda: moment)


def test_family_view_carries_the_season_theme(client, frozen_now):
    html = client.get("/").content.decode()
    assert '<style id="theme">:root{--bg:#0b1626;' in html
    assert 'data-theme="winter"' in html
    assert 'data-theme-url="/kiosk/theme"' in html
    assert "data-theme-preview-seconds" not in html
    assert '<span class="theme-motif" aria-hidden="true">❄️</span>' in html
    assert html.index('id="theme"') > html.index("kiosk.css")  # overrides the base styles


def test_holiday_theme_on_its_dates(client, monkeypatch):
    at(monkeypatch, 2026, 10, 28)
    html = client.get("/").content.decode()
    assert 'data-theme="halloween"' in html
    assert "--bg:#120a1a" in html
    assert "🎃🦇" in html


def test_default_theme_adds_no_style_block(client, frozen_now, db):
    ThemeOverride.set("default", None, by="Scott")
    html = client.get("/").content.decode()
    assert 'id="theme"' not in html
    assert 'data-theme="default"' in html
    assert "theme-motif" not in html


def test_standalone_pages_are_themed_too(client, frozen_now):
    for path in ("/week", "/lists/shopping", "/lists/notes"):
        html = client.get(path).content.decode()
        assert 'data-theme="winter"' in html, path
        assert '<style id="theme">' in html, path


def test_person_color_is_never_in_the_theme_block(client, frozen_now):
    html = client.get("/").content.decode()
    block = re.search(r'<style id="theme">(.*?)</style>', html).group(1)
    assert "--who" not in block and "--text" not in block and "--warn" not in block


def test_theme_script_is_loaded(client, frozen_now):
    html = client.get("/").content.decode()
    assert "js/theme.js" in html
    assert Path("static/js/theme.js").exists()


# --- /kiosk/theme -----------------------------------------------------------------------


def test_theme_endpoint(client, frozen_now):
    response = client.get("/kiosk/theme")
    assert response.status_code == 200
    assert response.json() == {"theme": "winter"}
    assert "no-store" in response["Cache-Control"]


def test_theme_endpoint_needs_an_enrolled_screen(client, settings):
    settings.KIOSK_REQUIRE_DEVICE = True
    assert client.get("/kiosk/theme").status_code == 403


def test_theme_endpoint_only_gets(client, frozen_now):
    assert client.post("/kiosk/theme").status_code == 405


def test_theme_endpoint_follows_the_override(client, frozen_now, db):
    ThemeOverride.set("easter", None, by="Scott")
    assert client.get("/kiosk/theme").json() == {"theme": "easter"}


def test_preview_sets_the_countdown_attribute(client, frozen_now):
    from hub.themes import resolver

    session = client.session
    resolver.set_preview(type("R", (), {"session": session})(), "christmas")
    session.save()
    html = client.get("/").content.decode()
    assert 'data-theme="christmas"' in html
    assert 'data-theme-preview-seconds="30"' in html


# --- CSS wiring ---------------------------------------------------------------------------


@pytest.mark.parametrize("hex_color", ["#0f1829", "#1c2942", "#2a3b5c", "#13233d"])
def test_panel_colors_are_variables_not_literals(hex_color):
    # Defined once in :root; every other use goes through the variable so themes reach it.
    assert CSS.count(hex_color) == 1, hex_color


@pytest.mark.parametrize("name", ["--panel-deep", "--panel-press", "--panel-press-2", "--panel-now"])
def test_new_variables_have_defaults_in_root(name):
    root = CSS.split("}", 1)[0]
    assert f"{name}:" in root
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `docker compose run --rm --build web pytest tests/test_themes_render.py -q`
Expected: failures (no style block, no `/kiosk/theme`, CSS still has literals).

- [ ] **Step 3: Write the code**

Create `hub/themes/context.py`:

```python
"""Context processor: the theme for this request, worked out only if a template asks."""

from django.utils.functional import SimpleLazyObject

from hub.themes import resolver


def theme(request):
    return {"theme_info": SimpleLazyObject(lambda: resolver.for_request(request))}
```

Create `hub/themes/views.py`:

```python
from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from hub.kiosk.access import kiosk_device_required
from hub.themes import resolver


@require_GET
@never_cache
@kiosk_device_required
def theme_state(request):
    """Which theme this screen should be showing now. `theme.js` polls it."""
    return JsonResponse({"theme": resolver.for_request(request).theme.slug})
```

In `hub/kiosk/urls.py` add the import and route (keep the existing imports and routes):

```python
from hub.themes import views as theme_views
```

```python
    path("kiosk/theme", theme_views.theme_state, name="theme"),
```

(Place the route after `kiosk/panel/<slug:name>`.)

In `config/settings.py` add `"hub.themes.context.theme",` as the last entry of `TEMPLATES[0]["OPTIONS"]["context_processors"]`.

Edit `templates/base.html`. After the `kiosk.css` link add the style block, and extend the `<head>` and `<body>`:

```html
{% load static %}<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1, user-scalable=no">
  <title>{% block title %}{{ household_name }}{% endblock %}</title>
  <link rel="stylesheet" href="{% static 'css/kiosk.css' %}">
  {% if theme_info.theme.css %}<style id="theme">{{ theme_info.theme.css }}</style>{% endif %}
  <script src="{% static 'vendor/htmx-2.0.11.min.js' %}" defer></script>
  <script src="{% static 'js/theme.js' %}" defer></script>
  {% if live_events_url %}<script src="{% static 'js/live.js' %}" defer></script>{% endif %}
  {% block head %}{% endblock %}
</head>
<body class="{% block body_class %}{% endblock %}" {% block body_attrs %}{% endblock %}{% if live_events_url %} data-live-url="{{ live_events_url }}"{% endif %}
      data-theme="{{ theme_info.theme.slug }}" data-theme-url="{% url 'kiosk:theme' %}"{% if theme_info.preview_seconds %} data-theme-preview-seconds="{{ theme_info.preview_seconds }}"{% endif %}
      hx-headers='{"X-CSRFToken": "{{ csrf_token }}"}'>
  {% block body %}{% endblock %}
</body>
</html>
```

(Django escapes `{{ theme_info.theme.css }}`; the CSS is hex colors, `:`, `;`, `{`, `}` and `-`, none of which are escaped, and the test asserts the exact string. The CSS only ever comes from `registry.py` constants.)

Edit `hub/kiosk/templates/kiosk/_panel_home.html`: change the heading line to

```html
    <h1 class="household">{{ household_name }}{% if theme_info.theme.motif %}<span class="theme-motif" aria-hidden="true">{{ theme_info.theme.motif }}</span>{% endif %}</h1>
```

Create `static/js/theme.js`:

```javascript
// Keeps a kiosk page on the right theme (M16).
// - Every 10 minutes, ask the server which theme should be showing; reload if it changed
//   (a page left open overnight would otherwise keep yesterday's theme).
// - During a parent's 30-second preview, reload when it ends so the page goes back.
// A reload never happens at night, while a PIN pad is open, or while a field has focus.
(function () {
  "use strict";
  const body = document.body;
  const url = body.dataset.themeUrl;
  if (!url || !body.classList.contains("kiosk")) return;

  const shown = body.dataset.theme;
  const POLL_MS = 10 * 60 * 1000;

  function safeToReload() {
    if (body.classList.contains("is-night")) return false;
    const modal = document.getElementById("modal");
    if (modal && modal.children.length) return false;
    const el = document.activeElement;
    return !(el && /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName));
  }

  async function check() {
    if (!safeToReload()) return;
    try {
      const response = await fetch(url, { headers: { Accept: "application/json" }, cache: "no-store" });
      if (!response.ok) return;
      const data = await response.json();
      if (data.theme && data.theme !== shown) window.location.reload();
    } catch (error) {
      // Offline: try again next time.
    }
  }

  setInterval(check, POLL_MS);

  const preview = Number(body.dataset.themePreviewSeconds || 0);
  if (preview > 0) {
    setTimeout(function revert() {
      if (safeToReload()) window.location.reload();
      else setTimeout(revert, 5000);
    }, preview * 1000 + 500);
  }
})();
```

Edit `static/css/kiosk.css`:

1. In the top `:root { ... }` block add, after `--warn`:

```css
  --panel-deep: #0f1829;
  --panel-press: #1c2942;
  --panel-press-2: #2a3b5c;
  --panel-now: #13233d;
```

2. Replace every other use (each literal must then appear exactly once in the file):
   - `background: #0f1829;` (two places: the agenda item and the week item) becomes `background: var(--panel-deep);`
   - `.week-item.is-all-day { background: color-mix(in srgb, var(--who) 28%, #0f1829); }` becomes `... 28%, var(--panel-deep)); }`
   - `.agenda-item.is-now { background: #13233d; ... }` becomes `background: var(--panel-now);`
   - `#1c2942` (three places: `.person-button:active`, `.pin-key`, `.nav-button:active`) becomes `var(--panel-press)`.
   - `.pin-key:active { background: #2a3b5c; }` becomes `var(--panel-press-2)`.

3. Append at the end of the file:

```css
/* --- Themes (milestone 16) ---------------------------------------------- */
.theme-motif {
  margin-left: 20px;
  font-size: 40px;
  letter-spacing: 6px;
  vertical-align: middle;
}
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `docker compose run --rm --build web pytest tests/test_themes_render.py -q`
Expected: all pass.

Then run the whole suite to catch pages that depended on the old CSS or on `base.html`:

Run: `docker compose run --rm --build web pytest -q`
Expected: all pass (the existing 397 plus the new theme tests). If an existing test asserts the exact `<body ...>` string, update that assertion to allow the new `data-theme` attributes.

- [ ] **Step 5: Look at it in a browser**

Start the app (`docker compose up --build -d`), open `http://localhost:8000/` in the browser pane at 1920x1080 (see README for the dev URL and kiosk enrollment, which is off in dev). Confirm: today's season theme shows with the motif beside the household name; nothing is unreadable; the `is-now` agenda row, week items and PIN pad still look like panels (not black or white boxes). Use a one-off override from a Django shell to look at each theme: `docker compose exec web python manage.py shell -c "from hub.themes.models import ThemeOverride as T; T.set('halloween', None, 'test')"`, reload, then `T.clear()`. Check at least Winter, Halloween, Christmas and Easter. Wait for a frame render before screenshots (the pane pauses rendering in the background). Record what you checked in the report.

- [ ] **Step 6: Lint and commit**

Run: `docker compose run --rm --build web ruff check . && docker compose run --rm web ruff format --check .`

```bash
git add hub/themes config/settings.py templates/base.html hub/kiosk static tests/test_themes_render.py
git commit -m "M16A: render themes on the kiosk (style block, motif, /kiosk/theme, theme.js)

Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

### Task 5: Parent Themes page, audit, docs

**Files:**
- Create: `hub/parents/templates/parents/themes.html`
- Modify: `hub/parents/views.py`, `hub/parents/urls.py`, `hub/parents/forms.py`, `static/css/kiosk.css`, `README.md`, `docs/phase2-plan.md`
- Test: `tests/test_themes_admin.py`

**Interfaces:**
- Consumes: `ThemeOverride.current/set/clear`, `resolver.active_theme`, `resolver.set_preview`, `registry.THEMES`, `parent_required`, `audit_source`, `_page`.
- Produces: `GET/POST /parent/themes` (URL name `parents:themes`); a "🎨 Themes" tab; audit actions `theme.override` and `theme.override_clear`.

POST `action` values: `use` (needs `theme` and `duration`), `preview` (needs `theme`), `clear`. `duration` is `"0"` (until I clear it) or a number of days (`"1"`, `"3"`, `"7"`, `"14"`, `"30"`); the override's last day is today plus (days minus 1), so "1" means just today. This replaces a date picker, which is awkward on a touch screen; the stored value is still an end date.

- [ ] **Step 1: Write the failing tests**

Create `tests/test_themes_admin.py`:

```python
"""Parent Themes page: set, clear and preview an override (M16)."""

from datetime import date

import pytest

from hub.audit.models import AuditLog
from hub.themes.models import ThemeOverride

pytestmark = pytest.mark.usefixtures("household", "frozen_now")  # frozen at Wed 2026-12-02


def enter_pin(client, slug, pin="1234"):
    return client.post(f"/kiosk/pin/{slug}", {"pin": pin})


def actions(name):
    return list(AuditLog.objects.filter(action=name))


# --- Access ------------------------------------------------------------------------------


def test_themes_page_needs_a_parent(client):
    assert client.get("/parent/themes")["Location"].startswith("/account/login?next=")
    enter_pin(client, "brian")
    assert client.get("/parent/themes").status_code == 403


def test_kid_cannot_change_the_theme(client):
    enter_pin(client, "brian")
    r = client.post("/parent/themes", {"action": "use", "theme": "easter", "duration": "0"})
    assert r.status_code == 403
    assert ThemeOverride.current() is None and not actions("theme.override")


def test_parent_sees_what_is_showing_and_why(client):
    enter_pin(client, "kathleen")
    response = client.get("/parent/themes")
    assert response.status_code == 200
    html = response.content.decode()
    assert "Winter" in html and "Season: Winter" in html
    assert 'href="/parent/themes"' in html  # the tab
    for name in ("Default", "Halloween", "Christmas", "Valentine&#x27;s Day"):
        assert name in html


# --- Use / clear -----------------------------------------------------------------------


def test_use_a_theme_until_cleared(client):
    enter_pin(client, "scott")
    r = client.post("/parent/themes", {"action": "use", "theme": "easter", "duration": "0"})
    assert r.status_code == 302 and r["Location"] == "/parent/themes"
    row = ThemeOverride.current()
    assert (row.slug, row.ends_on, row.set_by) == ("easter", None, "Scott")
    (entry,) = actions("theme.override")
    assert entry.actor.slug == "scott" and "Easter" in entry.summary
    assert entry.metadata == {"slug": "easter", "ends_on": None}
    assert "Manual override (until cleared)" in client.get("/parent/themes").content.decode()


@pytest.mark.parametrize(
    ("days", "last_day"),
    [("1", date(2026, 12, 2)), ("3", date(2026, 12, 4)), ("7", date(2026, 12, 8))],
)
def test_use_a_theme_for_some_days(client, days, last_day):
    enter_pin(client, "scott")
    client.post("/parent/themes", {"action": "use", "theme": "summer", "duration": days})
    assert ThemeOverride.current().ends_on == last_day
    (entry,) = actions("theme.override")
    assert entry.metadata["ends_on"] == last_day.isoformat()


def test_the_override_changes_what_the_kiosk_shows(client):
    enter_pin(client, "scott")
    client.post("/parent/themes", {"action": "use", "theme": "christmas", "duration": "0"})
    assert 'data-theme="christmas"' in client.get("/").content.decode()


@pytest.mark.parametrize(
    "data",
    [
        {"action": "use", "theme": "nope", "duration": "0"},
        {"action": "use", "theme": "easter", "duration": "5"},
        {"action": "use", "theme": "easter"},
        {"action": "use", "duration": "0"},
        {"action": "dance", "theme": "easter", "duration": "0"},
    ],
)
def test_bad_input_changes_nothing(client, data):
    enter_pin(client, "scott")
    r = client.post("/parent/themes", data)
    assert r.status_code in (200, 302)
    assert ThemeOverride.current() is None and not actions("theme.override")


def test_clear_the_override(client):
    ThemeOverride.set("easter", None, by="Scott")
    enter_pin(client, "kathleen")
    client.post("/parent/themes", {"action": "clear"})
    assert ThemeOverride.current() is None
    (entry,) = actions("theme.override_clear")
    assert entry.actor.slug == "kathleen" and "Easter" in entry.summary


def test_clearing_nothing_is_not_logged(client):
    enter_pin(client, "scott")
    client.post("/parent/themes", {"action": "clear"})
    assert not actions("theme.override_clear")


def test_page_offers_clear_only_when_an_override_exists(client):
    enter_pin(client, "scott")
    assert 'value="clear"' not in client.get("/parent/themes").content.decode()
    ThemeOverride.set("easter", None, by="Scott")
    assert 'value="clear"' in client.get("/parent/themes").content.decode()


# --- Preview ---------------------------------------------------------------------------


def test_preview_themes_this_browser_without_saving_or_logging(client):
    enter_pin(client, "scott")
    r = client.post("/parent/themes", {"action": "preview", "theme": "halloween"})
    assert r.status_code == 302
    html = client.get("/parent/themes").content.decode()
    assert 'data-theme="halloween"' in html
    assert 'data-theme-preview-seconds="30"' in html
    assert ThemeOverride.current() is None
    assert not AuditLog.objects.filter(action__startswith="theme.").exists()


def test_preview_of_an_unknown_theme_is_ignored(client):
    enter_pin(client, "scott")
    client.post("/parent/themes", {"action": "preview", "theme": "nope"})
    assert "data-theme-preview-seconds" not in client.get("/parent/themes").content.decode()
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `docker compose run --rm --build web pytest tests/test_themes_admin.py -q`
Expected: failures (404 for `/parent/themes`).

- [ ] **Step 3: Write the code**

In `hub/parents/forms.py` add imports `from datetime import date, timedelta` (keep the existing ones sorted) and `from hub.themes import registry`, and append:

```python
THEME_DURATIONS = [
    ("0", "Until I clear it"),
    ("1", "Just today"),
    ("3", "3 days"),
    ("7", "A week"),
    ("14", "2 weeks"),
    ("30", "A month"),
]


class ThemeForm(forms.Form):
    """Choosing a household theme. `duration` is days (0 = until cleared)."""

    theme = forms.ChoiceField(choices=[(slug, t.name) for slug, t in registry.THEMES.items()])
    duration = forms.ChoiceField(choices=THEME_DURATIONS, required=False, initial="0")

    def last_day(self, today: date) -> date | None:
        days = int(self.cleaned_data.get("duration") or 0)
        return today + timedelta(days=days - 1) if days else None
```

For `use`, `duration` must be present: in the view (below) a missing `duration` is treated as invalid; to keep `required=False` for `preview` (which has no duration), the view checks `"duration" in request.POST` for `use`.

In `hub/parents/views.py`:

- Add imports: `from hub.parents.forms import ... ThemeForm` (extend the existing import), `from hub.themes import registry, resolver` and `from hub.themes.models import ThemeOverride`.
- Add the section to `SECTIONS`, after `"screens"`: `("themes", "🎨 Themes"),`.
- Add the view after the Screens section:

```python
# --- Themes ---------------------------------------------------------------------------


@require_http_methods(["GET", "POST"])
@parent_required
def themes(request):
    """What the screens are showing, plus a manual override and a short preview."""
    if request.method == "POST":
        return _themes_post(request)
    today = clock.local_now().date()
    return _page(
        request,
        "parents/themes.html",
        "themes",
        resolved=resolver.active_theme(today),
        override=ThemeOverride.current(),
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
    wants_days = action == "use"
    if action not in ("use", "preview") or not form.is_valid() or (
        wants_days and "duration" not in request.POST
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
```

(`THEME_DURATIONS` must also be imported from `hub.parents.forms`.)

In `hub/parents/urls.py` add after the screens routes:

```python
    path("themes", views.themes, name="themes"),
```

Create `hub/parents/templates/parents/themes.html`:

```html
{% extends "parents/base.html" %}
{% block panel %}
<p class="panel-note">Showing now: <strong>{{ resolved.theme.name }}{% if resolved.theme.motif %} {{ resolved.theme.motif }}{% endif %}</strong> · {{ resolved.reason }}. Themes switch by themselves for seasons and holidays. Pick one here to use it instead. Screens pick up a change within 10 minutes.</p>
<form method="post" class="admin-form theme-form">
  {% csrf_token %}
  <ul class="admin-list">
    {% for t in themes %}
      <li class="admin-row">
        <label class="theme-choice">
          <input type="radio" name="theme" value="{{ t.slug }}"{% if t.slug == resolved.theme.slug %} checked{% endif %}>
          <span class="theme-swatch" aria-hidden="true">{% for color in t.swatch %}<i style="background: {{ color }}"></i>{% endfor %}</span>
          <span class="admin-main">
            <span class="admin-title">{{ t.name }}{% if t.motif %} <span aria-hidden="true">{{ t.motif }}</span>{% endif %}</span>
            <span class="admin-meta">{{ t.get_kind_label }}</span>
          </span>
        </label>
      </li>
    {% endfor %}
  </ul>
  <p class="field-label">How long?</p>
  <div class="chip-row">
    {% for value, label in durations %}
      <label class="chip radio-chip"><input type="radio" name="duration" value="{{ value }}"{% if forloop.first %} checked{% endif %}><span>{{ label }}</span></label>
    {% endfor %}
  </div>
  <div class="form-actions">
    {% if override %}<button type="submit" name="action" value="clear" class="nav-button">Back to automatic</button>{% endif %}
    <button type="submit" name="action" value="preview" class="nav-button">👀 Preview for 30 seconds</button>
    <button type="submit" name="action" value="use" class="done-button">Use this theme</button>
  </div>
</form>
{% endblock %}
```

This template calls `t.get_kind_label`; add that to `Theme` in `hub/themes/registry.py`:

```python
    @property
    def get_kind_label(self) -> str:
        return {"default": "Today's look", "season": "Season", "holiday": "Holiday"}[self.kind]
```

Append to `static/css/kiosk.css`:

```css
.theme-choice { display: flex; align-items: center; gap: 20px; flex: 1; min-height: 72px; cursor: pointer; }
.theme-choice input { position: absolute; opacity: 0; pointer-events: none; }
.theme-choice:has(input:checked) { outline: 4px solid var(--accent); outline-offset: 6px; border-radius: 14px; }
.theme-swatch {
  display: flex;
  flex: none;
  width: 120px;
  height: 56px;
  overflow: hidden;
  border: 2px solid var(--panel-edge);
  border-radius: 12px;
}
.theme-swatch i { flex: 1; }
.theme-form .field-label { margin: 24px 0 12px; }
```

Docs:
- `README.md`: in the Kiosk section add a short paragraph: themes switch by season and holiday, a parent can override or preview one under Parent tools → Themes, definitions live in `hub/themes/registry.py`, and adding a theme means adding a palette there (the tests check readability and that motifs are secular).
- `docs/phase2-plan.md`: add a milestone table row `| 16A | Household themes | ... |` after the M15 row with a short description and tests column, and change the roadmap bullet under "Themes for holidays, events and seasons" to say stage A (household themes) is built as M16A, with B and C to follow (spec link `docs/superpowers/specs/2026-12-05-themes-design.md`).

- [ ] **Step 4: Run the tests to verify they pass**

Run: `docker compose run --rm --build web pytest tests/test_themes_admin.py -q`
Expected: all pass.

Then the whole suite: `docker compose run --rm --build web pytest -q`
Expected: all pass. Existing tests that count parent tabs or list `SECTIONS` may need the new tab added; update them (the change is intended).

- [ ] **Step 5: Try it in a browser**

With the app running, open `http://localhost:8000/`, tap a parent avatar, enter PIN `1234` (dev PINs from `seed_profiles --dev-pins`), then Parent tools → 🎨 Themes at 1920x1080. Check: tiles and chips are at least 56px tall and easy to tap; the selected theme is clearly outlined; "Preview for 30 seconds" themes the page and it goes back after about 30 seconds; "Use this theme" shows the success toast; going back to the family view shows the chosen theme and motif; "Back to automatic" restores the season. Check Parent tools → Activity shows the override and clear entries. Note anything not checked (touch feel on real hardware).

- [ ] **Step 6: Lint, final suite, commit**

Run: `docker compose run --rm --build web ruff check . && docker compose run --rm web ruff format --check . && docker compose run --rm --build web pytest -q`
Expected: clean, all pass.

```bash
git add hub static tests README.md docs/phase2-plan.md
git commit -m "M16A: parent Themes page (override, preview, audit) and docs

Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

## Self-review notes

- **Spec coverage (stage A):** registry with the listed themes and motifs (Task 1); season and holiday rules incl. computed Easter and Thanksgiving (Task 2); override with optional end date, resolution order override then holiday then season, bad-slug and error fallback to Default (Task 3); style block, motif, `/kiosk/theme`, `theme.js` with night, PIN-pad and focus guards, contrast and secular tests, night mode untouched (Tasks 1 and 4); parent-only Themes page with current theme and reason, override form, Clear, 30-second Preview, audit of set and clear (Task 5).
- **Deliberate small deviations from the spec, to mention in the PR:** the end date is picked from presets ("Just today", 3 days, a week...) instead of a date picker (better on a touch screen; the stored value is still a date); the Themes page and its preview apply to the browser session that asked (the 30-second preview is per session, so it themes the parent's own screen and the family view on that same screen, not other screens); theme changes reach other screens within the 10-minute poll.
- **Not in this plan (by design):** per-person themes, birthdays, events, locks (stages B and C); `profile` argument of `active_theme` (added in stage B).
- **Names used across tasks:** `Resolved(theme, reason, source, preview_seconds)`, `resolver.active_theme(today)`, `resolver.for_request(request)`, `resolver.set_preview(request, slug)`, `ThemeOverride.current/set/clear`, `registry.THEMES/DEFAULT/get/TEXT/INK`, `Theme.variables/css/swatch/get_kind_label`, `calendar.holiday_for/season_for/easter/thanksgiving/holiday_windows`, context key `theme_info`, URL names `kiosk:theme` and `parents:themes`, audit actions `theme.override` and `theme.override_clear`.
