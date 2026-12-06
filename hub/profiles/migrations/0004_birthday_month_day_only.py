from datetime import date

from django.db import migrations, models

PLACEHOLDER_YEAR = 2000  # a leap year, so Feb 29 stays valid


def keep_month_and_day_only(apps, schema_editor):
    """Rewrite every stored birthday to the placeholder year, keeping its month and day."""
    Profile = apps.get_model("profiles", "Profile")
    for profile in Profile.objects.filter(birthday__isnull=False):
        b = profile.birthday
        if b.year != PLACEHOLDER_YEAR:
            profile.birthday = date(PLACEHOLDER_YEAR, b.month, b.day)
            profile.save(update_fields=["birthday"])


def noop(apps, schema_editor):
    # The original year was discarded on purpose and cannot be recovered; nothing to undo.
    pass


class Migration(migrations.Migration):
    dependencies = [("profiles", "0003_profile_birthday")]

    operations = [
        migrations.AlterField(
            model_name="profile",
            name="birthday",
            field=models.DateField(
                blank=True,
                help_text=(
                    "Optional. Only the month and day are kept (the year is a fixed placeholder); "
                    "no age or birth year is stored or shown."
                ),
                null=True,
            ),
        ),
        migrations.RunPython(keep_month_and_day_only, noop),
    ]
