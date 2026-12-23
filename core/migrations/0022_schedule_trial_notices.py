from django.db import migrations

NAME = "Trial Notices"
FUNC = "core.tasks.send_trial_notices"


def create_schedule(apps, schema_editor):
    Schedule = apps.get_model("django_q", "Schedule")
    if not Schedule.objects.filter(func=FUNC).exists():
        # "H" is django-q's hourly schedule type.
        Schedule.objects.create(name=NAME, func=FUNC, schedule_type="H", repeats=-1)


def remove_schedule(apps, schema_editor):
    apps.get_model("django_q", "Schedule").objects.filter(func=FUNC).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0021_oauth_trial_notices"),
        ("django_q", "0018_task_success_index"),
    ]

    operations = [migrations.RunPython(create_schedule, remove_schedule)]
