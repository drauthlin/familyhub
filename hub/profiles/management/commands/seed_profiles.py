"""Create missing household profiles from the people fixture.

Existing profiles are never changed, so edits made in the admin survive
restarts. Dev PINs (1234) are set only with --dev-pins, which refuses to run
unless HA_MODE=mock. Real PINs are set in the Django admin.
"""

import json

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from hub.kiosk.people import PEOPLE_FILE
from hub.profiles.models import Profile

DEV_PIN = "1234"


class Command(BaseCommand):
    help = "Create missing household profiles from hub/integrations/fixtures/people.json."

    def add_arguments(self, parser):
        parser.add_argument(
            "--dev-pins",
            action="store_true",
            help=f"Give profiles without a PIN the dev PIN {DEV_PIN} (mock mode only).",
        )

    def handle(self, *args, dev_pins=False, **options):
        if dev_pins and settings.HA_MODE != "mock":
            raise CommandError("--dev-pins is only allowed with HA_MODE=mock.")
        people = json.loads(PEOPLE_FILE.read_text(encoding="utf-8"))["people"]
        created = 0
        for order, person in enumerate(people):
            profile, was_created = Profile.objects.get_or_create(
                slug=person["slug"],
                defaults={
                    "display_name": person["name"],
                    "role": person["role"],
                    "is_admin": person.get("is_admin", False),
                    "color": person["color"],
                    "avatar": person["avatar"],
                    "calendar_entity": person.get("calendar") or "",
                    "sort_order": order,
                },
            )
            created += was_created
            if dev_pins and not profile.has_pin:
                profile.set_pin(DEV_PIN)
                profile.save()
        self.stdout.write(f"Profiles: {created} created, {len(people) - created} already there.")
