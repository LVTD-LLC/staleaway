from django.db import migrations


def grandfather(apps, schema_editor):
    """Every account that exists when paid plans launch keeps Pro at no charge."""
    apps.get_model("core", "Profile").objects.update(is_grandfathered=True)


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0018_access_billing_waitlist"),
    ]

    operations = [
        # Irreversible on purpose: a rollback must not strip access from founding accounts.
        migrations.RunPython(grandfather, migrations.RunPython.noop),
    ]
