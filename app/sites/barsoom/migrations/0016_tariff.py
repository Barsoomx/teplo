from datetime import datetime, time
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.db import migrations
from django.db.backends.base.schema import BaseDatabaseSchemaEditor
from django.db.migrations.state import StateApps

MOSCOW = ZoneInfo('Europe/Moscow')
T1_PRICE = Decimal('10.11')
T2_PRICE = Decimal('4.61')
SCHEDULES = (
    ('День 7–23', datetime(2022, 11, 14, tzinfo=MOSCOW), ((time(7), time(23)),)),
    ('Т1 6–10', datetime(2026, 11, 27, tzinfo=MOSCOW), ((time(6), time(10)),)),
)
MOVED_TO_THE_READING = datetime(2026, 11, 27, 19, 22, tzinfo=MOSCOW)
READING_TAKEN_AT = datetime(2026, 11, 18, 19, 59, tzinfo=MOSCOW)
READING = {'t1_kwh': Decimal('58176.154'), 't2_kwh': Decimal('25169.259'), 'note': 'Нартис-300'}


def seed_tariff(apps: StateApps, _schema_editor: BaseDatabaseSchemaEditor) -> None:
    schedules = apps.get_model('tariffs', 'TariffSchedule').objects
    peak = apps.get_model('tariffs', 'TariffPeak')
    for name, valid_from, intervals in SCHEDULES:
        schedule, created = schedules.get_or_create(
            valid_from=valid_from,
            defaults={'name': name, 't1_price': T1_PRICE, 't2_price': T2_PRICE},
        )
        if created:
            peak.objects.bulk_create([peak(schedule=schedule, start=start, end=end) for start, end in intervals])
    apps.get_model('tariffs', 'MeterReading').objects.get_or_create(taken_at=READING_TAKEN_AT, defaults=READING)


def remove_tariff(apps: StateApps, _schema_editor: BaseDatabaseSchemaEditor) -> None:
    apps.get_model('tariffs', 'MeterReading').objects.filter(taken_at=READING_TAKEN_AT).delete()
    apps.get_model('tariffs', 'TariffSchedule').objects.filter(
        valid_from__in=[*(valid_from for _name, valid_from, _intervals in SCHEDULES), MOVED_TO_THE_READING],
    ).delete()


class Migration(migrations.Migration):
    dependencies = [
        ('site_barsoom', '0015_office_presence'),
        ('tariffs', '0001_initial'),
    ]

    operations = [migrations.RunPython(seed_tariff, remove_tariff)]
