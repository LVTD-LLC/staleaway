from django.db import migrations

NAME = "Freshness Scans"
FUNC = "core.tasks.schedule_freshness_scans"


def create_schedule(apps, schema_editor):
    Schedule = apps.get_model("django_q", "Schedule")
    if not Schedule.objects.filter(func=FUNC).exists():
        # "D" is django-q's daily schedule type. The task itself picks sitemaps that are due.
        Schedule.objects.create(name=NAME, func=FUNC, schedule_type="D", repeats=-1)


def remove_schedule(apps, schema_editor):
    apps.get_model("django_q", "Schedule").objects.filter(func=FUNC).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0023_stale_content_detection"),
        ("django_q", "0018_task_success_index"),
    ]

    operations = [migrations.RunPython(create_schedule, remove_schedule)]
