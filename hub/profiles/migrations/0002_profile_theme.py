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
