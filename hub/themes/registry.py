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
    kind: str  # "default" | "season" | "holiday" | "event"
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

    @property
    def kid_ok(self) -> bool:
        """Kids pick from Default and the four seasons; holiday themes are for parents."""
        return self.kind in ("default", "season")

    @property
    def get_kind_label(self) -> str:
        return {
            "default": "Today's look",
            "season": "Season",
            "holiday": "Holiday",
            "event": "Special day",
        }[self.kind]


def _build() -> dict[str, Theme]:
    themes = [
        Theme(
            "default",
            "Default",
            "default",
        ),
        Theme(
            "winter",
            "Winter",
            "season",
            "❄️",
            "#0b1626",
            "#122238",
            "#25405f",
            "#7dd3fc",
            "#9fb3c8",
        ),
        Theme(
            "spring",
            "Spring",
            "season",
            "🌷",
            "#0d1a14",
            "#132a1f",
            "#27503a",
            "#86efac",
            "#a3bfae",
        ),
        Theme(
            "summer",
            "Summer",
            "season",
            "☀️",
            "#1a1405",
            "#2a2008",
            "#554215",
            "#fcd34d",
            "#c4b48a",
        ),
        Theme(
            "autumn",
            "Autumn",
            "season",
            "🍂",
            "#1c0f08",
            "#2e1a0e",
            "#5c3519",
            "#fb923c",
            "#c9a98e",
        ),
        Theme(
            "new_year",
            "New Year",
            "holiday",
            "🎆",
            "#0a0a1f",
            "#14142e",
            "#2f2f66",
            "#fbbf24",
            "#a5a5cc",
        ),
        Theme(
            "valentines",
            "Valentine's Day",
            "holiday",
            "💝",
            "#1f0a14",
            "#321221",
            "#63243f",
            "#f9a8d4",
            "#d0a3b8",
        ),
        Theme(
            "st_patricks",
            "St. Patrick's Day",
            "holiday",
            "🍀",
            "#07170c",
            "#0e2a15",
            "#1d5a2c",
            "#4ade80",
            "#9fc6a9",
        ),
        Theme(
            "easter",
            "Easter",
            "holiday",
            "🐰🥚🌷",
            "#17122a",
            "#241c40",
            "#463a7a",
            "#f0abfc",
            "#b8aedc",
        ),
        Theme(
            "fourth_of_july",
            "Fourth of July",
            "holiday",
            "🎆",
            "#0a1230",
            "#13204a",
            "#2a428f",
            "#f87171",
            "#a9b6dc",
        ),
        Theme(
            "halloween",
            "Halloween",
            "holiday",
            "🎃🦇",
            "#120a1a",
            "#1e1229",
            "#43275c",
            "#fb923c",
            "#bba3cc",
        ),
        Theme(
            "thanksgiving",
            "Thanksgiving",
            "holiday",
            "🦃🥧",
            "#1a0f06",
            "#2b1a0b",
            "#5a3a17",
            "#f59e0b",
            "#c7ad8c",
        ),
        Theme(
            "christmas",
            "Christmas",
            "holiday",
            "🎄🎁",
            "#0c1a10",
            "#142a1a",
            "#7f1d1d",
            "#fca5a5",
            "#a8c4ae",
        ),
        Theme(
            "birthday",
            "Birthday",
            "event",
            "🎂🎈🎉",
            "#170b2b",
            "#25133f",
            "#5b2f8f",
            "#ff9ad5",
            "#c6b4e0",
        ),
    ]
    return {t.slug: t for t in themes}


THEMES: dict[str, Theme] = _build()
DEFAULT: Theme = THEMES["default"]


def get(slug: str) -> Theme | None:
    return THEMES.get(slug)


def choices_for(profile) -> list[Theme]:
    """The themes this person may pick, in registry order."""
    return [t for t in THEMES.values() if t.kid_ok or not profile.is_kid]
