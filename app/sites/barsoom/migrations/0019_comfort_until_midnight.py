from datetime import time

from django.db import migrations
from django.db.backends.base.schema import BaseDatabaseSchemaEditor
from django.db.migrations.state import StateApps

LAST_QUARTER = time(23, 45)
MIDNIGHT = time(0)


def run_to_midnight(apps: StateApps, _schema_editor: BaseDatabaseSchemaEditor) -> None:
    apps.get_model('climate', 'ComfortPeriod').objects.filter(end=LAST_QUARTER).update(end=MIDNIGHT)


def stop_at_the_last_quarter(apps: StateApps, _schema_editor: BaseDatabaseSchemaEditor) -> None:
    periods = apps.get_model('climate', 'ComfortPeriod').objects.filter(end=MIDNIGHT)
    periods.filter(start__lt=LAST_QUARTER).update(end=LAST_QUARTER)


class Migration(migrations.Migration):
    dependencies = [
        ('site_barsoom', '0018_bathroom_2f_through_the_peak'),
        ('climate', '0018_comfort_window_until_midnight'),
    ]

    operations = [migrations.RunPython(run_to_midnight, stop_at_the_last_quarter)]
