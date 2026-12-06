"""Birthdays keep only the month and day (data minimization)."""

import importlib
import re
from datetime import date
from pathlib import Path

import pytest
from django.apps import apps

from hub.profiles.models import Profile

pytestmark = pytest.mark.usefixtures("household")

migration = importlib.import_module("hub.profiles.migrations.0004_birthday_month_day_only")


def test_the_data_migration_rewrites_every_year_to_2000_and_keeps_month_and_day():
    rows = {
        "scott": date(1990, 2, 14),
        "brian": date(2014, 12, 2),
        "mat": date(2016, 2, 29),
        "aiden": None,
    }
    for slug, day in rows.items():
        Profile.objects.filter(slug=slug).update(birthday=day)
    migration.keep_month_and_day_only(apps, None)
    got = {p.slug: p.birthday for p in Profile.objects.filter(slug__in=rows)}
    assert got == {
        "scott": date(2000, 2, 14),
        "brian": date(2000, 12, 2),
        "mat": date(2000, 2, 29),
        "aiden": None,
    }


def test_the_data_migration_is_safe_to_run_twice():
    Profile.objects.filter(slug="brian").update(birthday=date(2014, 12, 2))
    migration.keep_month_and_day_only(apps, None)
    migration.keep_month_and_day_only(apps, None)
    assert Profile.objects.get(slug="brian").birthday == date(2000, 12, 2)


def test_no_template_renders_a_birth_year_or_full_birthday():
    root = Path(__file__).resolve().parent.parent / "hub"
    offenders = [
        str(p)
        for p in root.rglob("*.html")
        if re.search(r"birthday\.(year|isoformat)|birthday\|date|birthday_text", p.read_text())
    ]
    assert offenders == []
