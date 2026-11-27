from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.db import migrations
from django.db.backends.base.schema import BaseDatabaseSchemaEditor
from django.db.migrations.state import StateApps

MOSCOW = ZoneInfo('Europe/Moscow')
PEAK_SCHEDULE = 'Т1 6–10'
SEEDED_FROM = datetime(2026, 11, 27, tzinfo=MOSCOW)
READING_TAKEN_AT = datetime(2026, 11, 27, 19, 22, tzinfo=MOSCOW)
READING = {'t1_kwh': Decimal('58480.135'), 't2_kwh': Decimal('25316.042'), 'note': 'Нартис-300'}


def start_at_the_reading(apps: StateApps, _schema_editor: BaseDatabaseSchemaEditor) -> None:
    schedules = apps.get_model('tariffs', 'TariffSchedule').objects
    if not schedules.filter(valid_from=READING_TAKEN_AT).exists():
        schedules.filter(name=PEAK_SCHEDULE, valid_from=SEEDED_FROM).update(valid_from=READING_TAKEN_AT)
    readings = apps.get_model('tariffs', 'MeterReading').objects
    if not readings.filter(taken_at=READING_TAKEN_AT).exists():
        readings.create(taken_at=READING_TAKEN_AT, **READING)


def remove_the_reading(apps: StateApps, _schema_editor: BaseDatabaseSchemaEditor) -> None:
    apps.get_model('tariffs', 'MeterReading').objects.filter(taken_at=READING_TAKEN_AT, **READING).delete()


class Migration(migrations.Migration):
    dependencies = [
        ('site_barsoom', '0016_tariff'),
        ('tariffs', '0002_energy_day_parts'),
    ]

    operations = [migrations.RunPython(start_at_the_reading, remove_the_reading)]
