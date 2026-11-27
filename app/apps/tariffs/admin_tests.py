from collections.abc import Iterator
from datetime import date, datetime, time
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest
from django.contrib.auth.models import User
from django.test import Client
from django.utils import translation
from freezegun import freeze_time

from apps.tariffs.factories import EnergyReportSettingsFactory, MeterReadingFactory
from apps.tariffs.models import EnergyReportSettings, MeterReading, TariffPeak, TariffSchedule
from apps.telemetry.models import JournalEntry

pytestmark = pytest.mark.django_db

SCHEDULE_POSTED = {
    'name': 'Т1 6–10',
    'valid_from_0': '2026-11-27',
    'valid_from_1': '00:00:00',
    't1_price': '10.11',
    't2_price': '4.61',
    'peaks-TOTAL_FORMS': '2',
    'peaks-INITIAL_FORMS': '0',
    'peaks-MIN_NUM_FORMS': '0',
    'peaks-MAX_NUM_FORMS': '1000',
    'peaks-0-start': '06:00',
    'peaks-0-end': '10:00',
}


@pytest.fixture
def f_admin_client() -> Iterator[Client]:
    client = Client(headers={'accept-language': 'ru'})
    client.force_login(User.objects.create_superuser(username='owner', password='owner-password'))  # noqa: S106
    with translation.override('ru'):
        yield client


def test_admin_stores_a_schedule_with_a_t1_interval_up_to_midnight(f_admin_client: Client) -> None:
    response = f_admin_client.post(
        '/admin/tariffs/tariffschedule/add/',
        {**SCHEDULE_POSTED, 'peaks-1-start': '22:00', 'peaks-1-end': '00:00'},
    )

    assert (response.status_code, sorted(TariffPeak.objects.values_list('start', 'end'))) == (
        302,
        [(time(6), time(10)), (time(22), time(0))],
    )


@pytest.mark.parametrize(
    ('second', 'message'),
    [
        ({'peaks-1-start': '09:00', 'peaks-1-end': '11:00'}, 'Интервалы Т1 одного расписания не должны пересекаться'),
        ({'peaks-1-start': '12:00', 'peaks-1-end': '11:00'}, 'Интервал должен кончаться позже начала'),
    ],
    ids=['overlapping', 'ending_before_its_start'],
)
def test_admin_refuses_t1_intervals_that_overlap_or_end_before_they_start(
    f_admin_client: Client,
    second: dict[str, str],
    message: str,
) -> None:
    response = f_admin_client.post('/admin/tariffs/tariffschedule/add/', {**SCHEDULE_POSTED, **second})

    assert (response.status_code, message in response.content.decode(), TariffSchedule.objects.exists()) == (
        200,
        True,
        False,
    )


MOSCOW = ZoneInfo('Europe/Moscow')
READING_POSTED = {
    'taken_at_0': '2026-11-27',
    'taken_at_1': '19:22:00',
    't1_kwh': '58480.135',
    't2_kwh': '25316.042',
    'note': '',
}


@pytest.fixture
def f_reading() -> MeterReading:
    return MeterReadingFactory.create(
        taken_at=datetime(2026, 11, 18, 19, 59, tzinfo=MOSCOW),
        t1_kwh=Decimal('58176.154'),
        t2_kwh=Decimal('25169.259'),
    )


@freeze_time('2026-11-27T17:00:00Z')
def test_admin_records_a_reading_through_the_panel_s_checks_and_journal(
    f_admin_client: Client,
    f_reading: MeterReading,
) -> None:
    response = f_admin_client.post('/admin/tariffs/meterreading/add/', READING_POSTED)

    assert (
        response.status_code,
        sorted(MeterReading.objects.values_list('t1_kwh', flat=True)),
        list(JournalEntry.objects.values_list('kind', flat=True)),
    ) == (302, [f_reading.t1_kwh, Decimal('58480.135')], ['meter_reading_recorded'])


@pytest.mark.parametrize(
    ('posted', 'message'),
    [
        ({'taken_at_1': '20:01:00'}, 'Показания не могут быть сняты позже текущей минуты'),
        ({'t1_kwh': '58000.000'}, 'Меньше предыдущих показаний: счётчик только прибавляет'),
    ],
    ids=['after_the_current_minute', 'below_the_reading_before'],
)
@freeze_time('2026-11-27T17:00:30Z')
def test_admin_refuses_a_reading_the_panel_would_refuse(
    f_admin_client: Client,
    f_reading: MeterReading,
    posted: dict[str, str],
    message: str,
) -> None:
    response = f_admin_client.post('/admin/tariffs/meterreading/add/', {**READING_POSTED, **posted})

    assert (
        response.status_code,
        message in response.content.decode(),
        MeterReading.objects.exclude(pk=f_reading.pk).exists(),
        JournalEntry.objects.exists(),
    ) == (200, True, False, False)


@freeze_time('2026-11-27T17:00:00Z')
def test_admin_corrects_a_reading_checked_against_the_others_but_not_itself(
    f_admin_client: Client,
    f_reading: MeterReading,
) -> None:
    response = f_admin_client.post(
        f'/admin/tariffs/meterreading/{f_reading.pk}/change/',
        {
            'taken_at_0': '2026-11-18',
            'taken_at_1': '19:59:00',
            't1_kwh': '58170.000',
            't2_kwh': '25169.259',
            'note': 'x',
        },
    )

    assert (
        response.status_code,
        MeterReading.objects.get(pk=f_reading.pk).t1_kwh,
        list(JournalEntry.objects.values_list('kind', flat=True)),
    ) == (302, Decimal('58170.000'), ['meter_reading_corrected'])


def test_admin_deletes_a_reading_through_the_journal(f_admin_client: Client, f_reading: MeterReading) -> None:
    response = f_admin_client.post(f'/admin/tariffs/meterreading/{f_reading.pk}/delete/', {'post': 'yes'})

    assert (
        response.status_code,
        MeterReading.objects.exists(),
        list(JournalEntry.objects.values_list('kind', flat=True)),
    ) == (
        302,
        False,
        ['meter_reading_deleted'],
    )


@pytest.fixture
def f_report_settings() -> EnergyReportSettings:
    return EnergyReportSettingsFactory.create(last_reported_on=date(2026, 11, 26))


def test_admin_switches_the_daily_summary_and_moves_its_time_but_keeps_the_last_day_sent(
    f_admin_client: Client,
    f_report_settings: EnergyReportSettings,
) -> None:
    response = f_admin_client.post(
        f'/admin/tariffs/energyreportsettings/{f_report_settings.pk}/change/',
        {'report_at': '09:30', 'last_reported_on': '2026-11-01'},
    )
    deleted = f_admin_client.post(f'/admin/tariffs/energyreportsettings/{f_report_settings.pk}/delete/')

    page = f_admin_client.get('/admin/tariffs/energyreportsettings/').content.decode()
    assert (
        response.status_code,
        deleted.status_code,
        list(EnergyReportSettings.objects.values_list('daily_report_live', 'report_at', 'last_reported_on')),
        'energyreportsettings/add/' in page,
    ) == (302, 403, [(False, time(9, 30), date(2026, 11, 26))], False)


def test_admin_index_names_the_report_settings_without_a_doubled_plural(f_admin_client: Client) -> None:
    page = f_admin_client.get('/admin/').content.decode()

    assert ('Energy report settings' in page, 'settingss' in page) == (True, False)
