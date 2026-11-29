from datetime import datetime
from zoneinfo import ZoneInfo

from django.db import migrations
from django.db.backends.base.schema import BaseDatabaseSchemaEditor
from django.db.migrations.state import StateApps

MOSCOW = ZoneInfo('Europe/Moscow')
ESTIMATED_PHASE = 'l2'
CLAMPED_AT = datetime(2026, 11, 29, 22, 51, tzinfo=MOSCOW)


def end_the_l2_estimate(apps: StateApps, _schema_editor: BaseDatabaseSchemaEditor) -> None:
    apps.get_model('power', 'LoadSettings').objects.filter(
        estimated_phase=ESTIMATED_PHASE,
        estimated_until__isnull=True,
    ).update(estimated_until=CLAMPED_AT)


def estimate_l2_again(apps: StateApps, _schema_editor: BaseDatabaseSchemaEditor) -> None:
    apps.get_model('power', 'LoadSettings').objects.filter(estimated_until=CLAMPED_AT).update(estimated_until=None)


class Migration(migrations.Migration):
    dependencies = [
        ('site_barsoom', '0020_daily_energy_report'),
        ('power', '0010_estimated_until'),
    ]

    operations = [migrations.RunPython(end_the_l2_estimate, estimate_l2_again)]
