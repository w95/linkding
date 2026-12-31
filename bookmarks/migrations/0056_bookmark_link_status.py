from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("bookmarks", "0055_userprofile_mark_as_read_without_confirmation"),
    ]

    operations = [
        migrations.AddField(
            model_name="bookmark",
            name="link_checked_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="bookmark",
            name="link_status",
            field=models.CharField(
                blank=True,
                choices=[("ok", "OK"), ("broken", "Broken"), ("unknown", "Unknown")],
                max_length=16,
                null=True,
            ),
        ),
    ]
