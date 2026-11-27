from datetime import time

from django.db import migrations
from django.db.backends.base.schema import BaseDatabaseSchemaEditor
from django.db.migrations.state import StateApps
from django.db.models import Q

ZONE = 'bathroom-2f'
SEEDED_START = time(12)
MOVED_START = time(9)
WINDOW_END = time(13)


def heat_through_the_peak(apps: StateApps, _schema_editor: BaseDatabaseSchemaEditor) -> None:
    zone = apps.get_model('climate', 'Zone').objects.filter(slug=ZONE).first()
    if zone is None:
        return

    apps.get_model('climate', 'Zone').objects.filter(pk=zone.pk).update(peak_exempt=True)
    _move(apps, zone, SEEDED_START, MOVED_START)


def wait_out_the_peak(apps: StateApps, _schema_editor: BaseDatabaseSchemaEditor) -> None:
    zone = apps.get_model('climate', 'Zone').objects.filter(slug=ZONE).first()
    if zone is None:
        return

    apps.get_model('climate', 'Zone').objects.filter(pk=zone.pk).update(peak_exempt=False)
    _move(apps, zone, MOVED_START, SEEDED_START)


def _move(apps: StateApps, zone: object, start: time, moved: time) -> None:
    periods = apps.get_model('climate', 'ComfortPeriod').objects
    room_id = getattr(zone, 'room_id', None)
    owned = Q(zone=zone) if room_id is None else Q(zone=zone) | Q(room_climate__room_id=room_id)
    for period in periods.filter(owned, start=start, end=WINDOW_END):
        same_day = periods.filter(weekday=period.weekday, zone_id=period.zone_id, room_climate_id=period.room_climate_id)
        clashes = same_day.exclude(pk=period.pk).filter(start__lt=WINDOW_END, end__gt=moved).exists()
        if not clashes:
            periods.filter(pk=period.pk).update(start=moved)


class Migration(migrations.Migration):
    dependencies = [
        ('site_barsoom', '0017_tariff_from_the_reading'),
        ('climate', '0017_zone_peak_exempt'),
    ]

    operations = [migrations.RunPython(heat_through_the_peak, wait_out_the_peak)]
