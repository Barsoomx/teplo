from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from django.utils import translation

from apps.devices.domain.kinds import DeviceKind
from apps.notifications.domain.alerts import AlertKind, AlertTransition
from apps.notifications.domain.outage import Outage
from apps.notifications.services.messages import (
    AlertContent,
    EnergyReportContent,
    OutageContent,
    alert_text,
    alert_text_from_payload,
    delivery_check_text,
    duration_text,
    interval_parts,
    outage_text,
)
from apps.tariffs.domain.energy import EnergyAmount
from apps.tariffs.domain.meter import EnergyForecast, ForecastBasis
from apps.tariffs.domain.report import EnergyReport

SINCE = datetime(2026, 10, 31, 17, 24, 30, tzinfo=UTC)
AT = datetime(2026, 10, 31, 17, 40, tzinfo=UTC)
PANEL_URL = 'http://192.0.2.1:8088/'
POWER_CUT = Outage(
    began_at=datetime(2026, 10, 31, 17, 24, 50, tzinfo=UTC),
    ended_at=datetime(2026, 10, 31, 17, 33, 10, tzinfo=UTC),
    power_cut=True,
)
PAYLOAD = {
    'kind': 'device_lost',
    'subject': 'thermostat-kitchen',
    'name': 'Кухня',
    'device_kind': 'thermostat',
    'since': '2026-10-31T17:24:30Z',
}


@pytest.fixture
def russian() -> Iterator[None]:
    with translation.override('ru'):
        yield


@pytest.fixture
def english() -> Iterator[None]:
    with translation.override('en'):
        yield


@pytest.fixture
def f_boiler_lost() -> AlertContent:
    return AlertContent(
        kind=AlertKind.DEVICE_LOST,
        transition=AlertTransition.RAISED,
        name='Бойлер 1 этаж',
        device_kind=DeviceKind.PLUG,
        since=datetime(2026, 11, 1, 18, 15, tzinfo=UTC),
    )


@pytest.fixture
def f_late_evening_outage() -> OutageContent:
    return OutageContent(
        outage=Outage(
            began_at=datetime(2026, 10, 31, 20, 10, tzinfo=UTC),
            ended_at=datetime(2026, 10, 31, 20, 40, tzinfo=UTC),
            power_cut=False,
        ),
        panel_url=PANEL_URL,
    )


@pytest.fixture
def f_power_cut_content() -> OutageContent:
    return OutageContent(outage=POWER_CUT, panel_url=PANEL_URL)


@pytest.mark.usefixtures('russian')
@pytest.mark.parametrize(
    ('kind', 'transition', 'device_kind', 'expected'),
    [
        (
            AlertKind.DEVICE_LOST,
            AlertTransition.RAISED,
            DeviceKind.THERMOSTAT,
            'Кухня: нет связи с термостатом с 20:24',
        ),
        (AlertKind.DEVICE_LOST, AlertTransition.RAISED, DeviceKind.PLUG, 'Кухня: нет связи с розеткой с 20:24'),
        (AlertKind.DEVICE_LOST, AlertTransition.CLEARED, DeviceKind.THERMOSTAT, 'Кухня: термостат снова на связи'),
        (AlertKind.DEVICE_LOST, AlertTransition.CLEARED, DeviceKind.PLUG, 'Кухня: розетка снова на связи'),
        (
            AlertKind.ZONE_OFF,
            AlertTransition.RAISED,
            DeviceKind.THERMOSTAT,
            'Кухня: термостат выключен с 20:24, хотя по расписанию должен греть',
        ),
        (
            AlertKind.ZONE_OFF,
            AlertTransition.CLEARED,
            DeviceKind.THERMOSTAT,
            'Кухня: термостат снова работает по расписанию',
        ),
    ],
)
def test_alert_reads_in_russian(
    kind: AlertKind,
    transition: AlertTransition,
    device_kind: DeviceKind,
    expected: str,
) -> None:
    assert alert_text(kind, transition, 'Кухня', device_kind, SINCE, AT) == expected


@pytest.mark.usefixtures('russian')
@pytest.mark.parametrize(
    ('transition', 'name', 'device_kind', 'expected'),
    [
        (
            AlertTransition.RAISED,
            'Воздух: кухня',
            DeviceKind.TEMPERATURE_SENSOR,
            'Воздух: кухня: нет связи с датчиком с 20:24',
        ),
        (
            AlertTransition.CLEARED,
            'Воздух: кухня',
            DeviceKind.TEMPERATURE_SENSOR,
            'Воздух: кухня: датчик снова на связи',
        ),
        (AlertTransition.RAISED, 'Фазометр', DeviceKind.PHASE_METER, 'Фазометр: нет связи с 20:24'),
        (AlertTransition.CLEARED, 'Фазометр', DeviceKind.PHASE_METER, 'Фазометр: снова на связи'),
    ],
)
def test_sensor_and_phase_meter_alerts_read_in_russian(
    transition: AlertTransition,
    name: str,
    device_kind: DeviceKind,
    expected: str,
) -> None:
    assert alert_text(AlertKind.DEVICE_LOST, transition, name, device_kind, SINCE, AT) == expected


@pytest.mark.usefixtures('russian')
@pytest.mark.parametrize(
    ('kind', 'device_kind', 'expected'),
    [
        (AlertKind.DEVICE_LOST, DeviceKind.THERMOSTAT, 'Кухня: нет связи с термостатом'),
        (AlertKind.DEVICE_LOST, DeviceKind.PLUG, 'Кухня: нет связи с розеткой'),
        (AlertKind.DEVICE_LOST, DeviceKind.TEMPERATURE_SENSOR, 'Кухня: нет связи с датчиком'),
        (AlertKind.DEVICE_LOST, DeviceKind.PHASE_METER, 'Кухня: нет связи'),
        (AlertKind.ZONE_OFF, DeviceKind.THERMOSTAT, 'Кухня: термостат выключен, хотя по расписанию должен греть'),
    ],
)
def test_alert_without_a_trusted_time_names_none(kind: AlertKind, device_kind: DeviceKind, expected: str) -> None:
    assert alert_text(kind, AlertTransition.RAISED, 'Кухня', device_kind, None, AT) == expected


@pytest.mark.usefixtures('russian')
def test_alert_since_an_earlier_day_names_the_date() -> None:
    text = alert_text(
        AlertKind.DEVICE_LOST,
        AlertTransition.RAISED,
        'Кухня',
        DeviceKind.THERMOSTAT,
        SINCE,
        AT + timedelta(days=1),
    )

    assert text == 'Кухня: нет связи с термостатом с 31 октября 20:24'


@pytest.mark.usefixtures('english')
def test_alert_follows_the_active_language() -> None:
    text = alert_text(AlertKind.DEVICE_LOST, AlertTransition.RAISED, 'Kitchen', DeviceKind.THERMOSTAT, SINCE, AT)

    assert text == 'Kitchen: no connection to the thermostat since 20:24'


@pytest.mark.usefixtures('russian')
@pytest.mark.parametrize(
    ('began_at', 'ended_at', 'at', 'expected'),
    [
        (
            datetime(2026, 10, 31, 17, 24, 50, tzinfo=UTC),
            datetime(2026, 10, 31, 17, 33, 10, tzinfo=UTC),
            datetime(2026, 10, 31, 17, 40, tzinfo=UTC),
            'teplo снова работает. Перерыв 20:24–20:33 (9 мин)',
        ),
        (
            datetime(2026, 10, 31, 16, 0, tzinfo=UTC),
            datetime(2026, 10, 31, 17, 5, tzinfo=UTC),
            datetime(2026, 10, 31, 17, 10, tzinfo=UTC),
            'teplo снова работает. Перерыв 19:00–20:05 (1 ч 5 мин)',
        ),
        (
            datetime(2026, 10, 31, 15, 0, tzinfo=UTC),
            datetime(2026, 10, 31, 17, 0, tzinfo=UTC),
            datetime(2026, 10, 31, 17, 5, tzinfo=UTC),
            'teplo снова работает. Перерыв 18:00–20:00 (2 ч)',
        ),
        (
            datetime(2026, 10, 31, 20, 10, tzinfo=UTC),
            datetime(2026, 10, 31, 20, 40, tzinfo=UTC),
            datetime(2026, 10, 31, 21, 20, tzinfo=UTC),
            'teplo снова работает. Перерыв 31 октября 23:10–23:40 (30 мин)',
        ),
        (
            datetime(2026, 10, 31, 20, 50, tzinfo=UTC),
            datetime(2026, 10, 31, 21, 20, tzinfo=UTC),
            datetime(2026, 10, 31, 21, 25, tzinfo=UTC),
            'teplo снова работает. Перерыв 31 октября 23:50–00:20 (30 мин)',
        ),
        (
            datetime(2026, 10, 30, 20, 0, tzinfo=UTC),
            datetime(2026, 10, 30, 22, 0, tzinfo=UTC),
            datetime(2026, 11, 1, 9, 0, tzinfo=UTC),
            'teplo снова работает. Перерыв 30 октября 23:00–31 октября 01:00 (2 ч)',
        ),
    ],
    ids=[
        'minutes',
        'hours_and_minutes',
        'whole_hours',
        'sent_after_midnight',
        'across_midnight',
        'across_an_earlier_midnight',
    ],
)
def test_outage_reads_as_a_local_interval(began_at: datetime, ended_at: datetime, at: datetime, expected: str) -> None:
    assert outage_text(Outage(began_at=began_at, ended_at=ended_at, power_cut=False), at, PANEL_URL) == expected


@pytest.mark.usefixtures('russian')
@pytest.mark.parametrize(
    ('panel_url', 'expected'),
    [
        (
            PANEL_URL,
            'teplo снова работает. Перерыв 20:24–20:33 (9 мин)\nОтметь причину в панели: http://192.0.2.1:8088/',
        ),
        ('', 'teplo снова работает. Перерыв 20:24–20:33 (9 мин)\nОтметь причину в панели.'),
    ],
    ids=['with_the_panel_url', 'without_the_panel_url'],
)
def test_power_cut_notice_asks_to_mark_the_cause_in_the_panel(panel_url: str, expected: str) -> None:
    assert outage_text(POWER_CUT, AT, panel_url) == expected


@pytest.mark.usefixtures('english')
def test_power_cut_notice_follows_the_active_language() -> None:
    assert outage_text(POWER_CUT, AT, PANEL_URL) == (
        'teplo is running again. Outage 20:24–20:33 (9 min)\nMark the cause in the panel: http://192.0.2.1:8088/'
    )


@pytest.mark.usefixtures('russian')
@pytest.mark.parametrize(
    ('began_at', 'ended_at', 'at', 'expected'),
    [
        (
            datetime(2026, 10, 31, 17, 24, 50, tzinfo=UTC),
            datetime(2026, 10, 31, 17, 33, 10, tzinfo=UTC),
            datetime(2026, 10, 31, 17, 40, tzinfo=UTC),
            {'began': '20:24', 'ended': '20:33', 'duration': '9 мин'},
        ),
        (
            datetime(2026, 10, 31, 20, 50, tzinfo=UTC),
            datetime(2026, 10, 31, 21, 20, tzinfo=UTC),
            datetime(2026, 11, 1, 9, 0, tzinfo=UTC),
            {'began': '31 октября 23:50', 'ended': '00:20', 'duration': '30 мин'},
        ),
    ],
    ids=['today', 'on_an_earlier_day'],
)
def test_interval_parts_name_the_date_only_off_the_reference_day(
    began_at: datetime,
    ended_at: datetime,
    at: datetime,
    expected: dict[str, str],
) -> None:
    assert interval_parts(began_at, ended_at, at) == expected


@pytest.mark.usefixtures('russian')
@pytest.mark.parametrize(
    ('duration', 'expected'),
    [
        (timedelta(minutes=40, seconds=59), '40 мин'),
        (timedelta(hours=3), '3 ч'),
        (timedelta(hours=2, minutes=40), '2 ч 40 мин'),
    ],
    ids=['minutes', 'hours', 'hours_and_minutes'],
)
def test_duration_reads_in_whole_hours_and_minutes(duration: timedelta, expected: str) -> None:
    assert duration_text(duration) == expected


@pytest.mark.usefixtures('russian')
@pytest.mark.parametrize(
    ('at', 'expected'),
    [
        (datetime(2026, 11, 1, 18, 28, tzinfo=UTC), 'Бойлер 1 этаж: нет связи с розеткой с 21:15'),
        (datetime(2026, 11, 3, 19, 0, tzinfo=UTC), 'Бойлер 1 этаж: нет связи с розеткой с 1 ноября 21:15'),
    ],
)
def test_alert_content_is_dated_against_the_moment_it_is_written(
    f_boiler_lost: AlertContent,
    at: datetime,
    expected: str,
) -> None:
    assert f_boiler_lost.text(at) == expected


@pytest.mark.usefixtures('russian')
def test_outage_content_dates_the_interval_against_the_sending(f_late_evening_outage: OutageContent) -> None:
    text = f_late_evening_outage.text(datetime(2026, 10, 31, 21, 20, tzinfo=UTC))

    assert text == 'teplo снова работает. Перерыв 31 октября 23:10–23:40 (30 мин)'


@pytest.mark.usefixtures('russian')
def test_power_cut_content_links_the_panel(f_power_cut_content: OutageContent) -> None:
    assert f_power_cut_content.text(AT) == (
        'teplo снова работает. Перерыв 20:24–20:33 (9 мин)\nОтметь причину в панели: http://192.0.2.1:8088/'
    )


@pytest.mark.usefixtures('russian')
@pytest.mark.parametrize(
    ('transition', 'expected'),
    [
        (AlertTransition.RAISED, 'Кухня: нет связи с термостатом с 20:24'),
        (AlertTransition.CLEARED, 'Кухня: термостат снова на связи'),
    ],
)
def test_journaled_alert_reads_like_the_message(transition: AlertTransition, expected: str) -> None:
    assert alert_text_from_payload(transition, PAYLOAD, AT) == expected


@pytest.mark.usefixtures('russian')
def test_journaled_alert_without_a_time_reads_without_one() -> None:
    text = alert_text_from_payload(AlertTransition.RAISED, {**PAYLOAD, 'since': None}, AT)

    assert text == 'Кухня: нет связи с термостатом'


@pytest.mark.parametrize(
    'payload',
    [
        {},
        {**PAYLOAD, 'kind': 'meteor'},
        {**PAYLOAD, 'device_kind': 'toaster'},
        {**PAYLOAD, 'since': 'yesterday'},
        {**PAYLOAD, 'since': '2026-10-31T17:24:30'},
        {**PAYLOAD, 'kind': 'phase_overload', 'amps': 'many'},
    ],
)
def test_unreadable_journal_payload_gives_no_text(payload: dict[str, object]) -> None:
    assert alert_text_from_payload(AlertTransition.RAISED, payload, AT) is None


@pytest.mark.usefixtures('russian')
@pytest.mark.parametrize(
    ('transition', 'amps', 'expected'),
    [
        (AlertTransition.RAISED, Decimal('31.27'), 'Фаза L2 перегружена: 31,3 А'),
        (AlertTransition.RAISED, Decimal('31.00'), 'Фаза L2 перегружена: 31 А'),
        (AlertTransition.RAISED, None, 'Фаза L2 перегружена'),
        (AlertTransition.CLEARED, None, 'Фаза L2 снова в норме'),
    ],
    ids=['raised', 'raised_on_a_whole_ampere', 'raised_without_a_current', 'cleared'],
)
def test_phase_overload_reads_in_russian(transition: AlertTransition, amps: Decimal | None, expected: str) -> None:
    assert alert_text(AlertKind.PHASE_OVERLOAD, transition, 'L2', DeviceKind.PHASE_METER, SINCE, AT, amps) == expected


@pytest.mark.usefixtures('english')
def test_phase_overload_reads_in_english() -> None:
    text = alert_text(
        AlertKind.PHASE_OVERLOAD,
        AlertTransition.RAISED,
        'L2',
        DeviceKind.PHASE_METER,
        SINCE,
        AT,
        Decimal('31.27'),
    )

    assert text == 'Phase L2 is overloaded: 31.3 A'


@pytest.mark.usefixtures('russian')
def test_journaled_phase_overload_reads_with_its_current() -> None:
    payload = {
        **PAYLOAD,
        'kind': 'phase_overload',
        'subject': 'l2',
        'name': 'L2',
        'device_kind': 'phase_meter',
        'amps': '31.27',
    }

    assert alert_text_from_payload(AlertTransition.RAISED, payload, AT) == 'Фаза L2 перегружена: 31,3 А'


@pytest.mark.usefixtures('russian')
def test_delivery_check_reads_in_russian() -> None:
    assert delivery_check_text() == 'teplo: проверка связи. Оповещения будут приходить в этот чат'


READING_AT = datetime(2026, 11, 27, 16, 22, tzinfo=UTC)
MONTH = EnergyForecast(
    amount=EnergyAmount(t1_kwh=Decimal(95), t2_kwh=Decimal(1310), cost=Decimal('8104.40')),
    period_end=READING_AT + timedelta(days=30),
    basis=ForecastBasis.LAST_7_DAYS,
)
REPORT = EnergyReport(
    day=date(2026, 11, 28),
    amount=EnergyAmount(t1_kwh=Decimal('3.112'), t2_kwh=Decimal('45.104'), cost=Decimal('289.40')),
    corrected=True,
    coverage=Decimal(1),
    since=READING_AT,
    since_cost=Decimal('1240.20'),
    forecast=MONTH,
)


@pytest.mark.usefixtures('russian')
@pytest.mark.parametrize(
    ('report', 'expected'),
    [
        (
            REPORT,
            'Вчера: 48,2 кВт·ч (Т1 3,1 · Т2 45,1), 289 ₽. С 27.11: 1\xa0240 ₽, прогноз на месяц ≈ 8\xa0104 ₽.',
        ),
        (
            replace(REPORT, corrected=False, coverage=Decimal('0.8700'), forecast=None),
            'Вчера: 48,2 кВт·ч (Т1 3,1 · Т2 45,1), 289 ₽. Без поправки по показаниям счётчика. '
            'teplo видел 87% минут. С 27.11: 1\xa0240 ₽.',
        ),
        (
            replace(REPORT, forecast=replace(MONTH, basis=ForecastBasis.PERIOD_ENDED)),
            'Вчера: 48,2 кВт·ч (Т1 3,1 · Т2 45,1), 289 ₽. С 27.11: 1\xa0240 ₽. '
            'Месяц закончился 27.12: 8\xa0104 ₽, внеси новые показания.',
        ),
        (
            replace(REPORT, since=None, since_cost=None, forecast=None),
            'Вчера: 48,2 кВт·ч (Т1 3,1 · Т2 45,1), 289 ₽.',
        ),
    ],
    ids=['corrected_with_the_forecast', 'uncorrected_and_partly_seen', 'month_ended', 'before_the_readings'],
)
def test_daily_energy_report_reads_in_russian(report: EnergyReport, expected: str) -> None:
    assert EnergyReportContent(report=report).text(AT) == expected
