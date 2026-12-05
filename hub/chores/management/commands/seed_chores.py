"""Create the sample chores from hub/integrations/fixtures/chores.json.

Mock mode only, and only when there are no chores yet, so it never touches
chores a parent has set up.
"""

import json
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from hub.chores.models import Chore, weekdays_mask
from hub.core import clock
from hub.profiles.models import Profile

CHORES_FILE = Path(settings.BASE_DIR) / "hub" / "integrations" / "fixtures" / "chores.json"


class Command(BaseCommand):
    help = "Create sample chores (HA_MODE=mock only, and only if there are none)."

    def handle(self, *args, **options):
        if settings.HA_MODE != "mock":
            raise CommandError("seed_chores is only allowed with HA_MODE=mock.")
        if Chore.objects.exists():
            self.stdout.write("Chores: already set up, nothing created.")
            return
        today = clock.local_now().date()
        rows = json.loads(CHORES_FILE.read_text(encoding="utf-8"))["chores"]
        for row in rows:
            chore = Chore.objects.create(
                title=row["title"],
                icon=row.get("icon", "✅"),
                points=row["points"],
                recurrence=row["recurrence"],
                weekdays=weekdays_mask(row.get("weekdays", [])),
                rotation=row.get("rotation", False),
                starts_on=today,
            )
            chore.assignees.set(Profile.objects.filter(slug__in=row["assignees"]))
        self.stdout.write(f"Chores: {len(rows)} created.")
