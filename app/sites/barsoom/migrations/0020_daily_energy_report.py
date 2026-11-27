from datetime import time

from django.db import migrations
from django.db.backends.base.schema import BaseDatabaseSchemaEditor
from django.db.migrations.state import StateApps

REPORT_AT = time(10, 5)


def send_the_daily_report(apps: StateApps, _schema_editor: BaseDatabaseSchemaEditor) -> None:
    report_settings = apps.get_model('tariffs', 'EnergyReportSettings').objects
    if not report_settings.exists():
        report_settings.create(daily_report_live=True, report_at=REPORT_AT)


def stop_the_daily_report(apps: StateApps, _schema_editor: BaseDatabaseSchemaEditor) -> None:
    apps.get_model('tariffs', 'EnergyReportSettings').objects.filter(
        daily_report_live=True,
        report_at=REPORT_AT,
    ).delete()


class Migration(migrations.Migration):
    dependencies = [
        ('site_barsoom', '0019_comfort_until_midnight'),
        ('tariffs', '0003_energy_report_settings'),
    ]

    operations = [migrations.RunPython(send_the_daily_report, stop_the_daily_report)]
