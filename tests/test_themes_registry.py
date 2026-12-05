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
ALLOWED_MOTIF = set("❄☀🍂🌷🎆💝🍀🐰🥚🎃🦇🦃🥧🎄🎁⛄🎂🎈🎉")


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
        "birthday",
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
        assert theme.kind in {"default", "season", "holiday", "event"}


def test_the_birthday_theme_is_for_parents_not_kids_pickers():
    birthday = THEMES["birthday"]
    assert (birthday.kind, birthday.motif) == ("event", "🎂🎈🎉")
    assert birthday.kid_ok is False
    assert birthday.get_kind_label == "Special day"
