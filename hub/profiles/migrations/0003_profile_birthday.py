from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("profiles", "0002_profile_theme")]

    operations = [
        migrations.AddField(
            model_name="profile",
            name="birthday",
            field=models.DateField(
                blank=True,
                help_text="Optional. Only the month and day are used; no age is ever shown.",
                null=True,
            ),
        ),
        migrations.AddField(
            model_name="profile",
            name="show_birthday",
            field=models.BooleanField(
                default=False,
                help_text="Opt-in: greet this person on the family screen on their birthday.",
            ),
        ),
    ]
