from collections.abc import Iterator
from dataclasses import replace
from datetime import datetime
from decimal import Decimal
from unittest import mock
from unittest.mock import MagicMock
from zoneinfo import ZoneInfo

import pytest
from django.db import IntegrityError, OperationalError
from django.test import Client

from apps.core.domain.errors import SettingsRejectedError
from apps.core.domain.settings import SettingProblem
from apps.tariffs.domain.meter import MeterReadingRecord
from apps.tariffs.usecases.get_energy_summary import GetEnergySummaryOutputDTO
from apps.tariffs.usecases.record_meter_reading import RecordMeterReadingInputDTO, RecordMeterReadingOutputDTO

pytestmark = pytest.mark.django_db

MOSCOW = ZoneInfo('Europe/Moscow')
NOW = datetime(2026, 11, 27, 9, 0, tzinfo=MOSCOW)
TAKEN_AT = datetime(2026, 11, 27, 8, 30, tzinfo=MOSCOW)
POSTED = {'taken_at': '2026-11-27T08:30', 't1_kwh': '58290,123', 't2_kwh': '25301.5', 'note': 'Нартис'}


@pytest.fixture
def m_summary_use_case(energy_summary: GetEnergySummaryOutputDTO) -> Iterator[MagicMock]:
    with mock.patch('apps.panel.views.record_meter_reading.GetEnergySummaryUseCase') as use_case:
        use_case.init.return_value.execute.return_value = energy_summary
        yield use_case


@pytest.fixture
def m_record_use_case() -> Iterator[MagicMock]:
    with mock.patch('apps.panel.views.record_meter_reading.RecordMeterReadingUseCase') as use_case:
        use_case.init.return_value.execute.return_value = RecordMeterReadingOutputDTO(
            reading=MeterReadingRecord(
                id=3,
                taken_at=TAKEN_AT,
                t1_kwh=Decimal('58290.123'),
                t2_kwh=Decimal('25301.500'),
                note='Нартис',
            ),
        )
        yield use_case


@pytest.fixture
def m_rejecting_record_use_case() -> Iterator[MagicMock]:
    with mock.patch('apps.panel.views.record_meter_reading.RecordMeterReadingUseCase') as use_case:
        use_case.init.return_value.execute.side_effect = SettingsRejectedError(
            (SettingProblem(field='t1_kwh', code='below_previous_reading'),),
        )
        yield use_case


@pytest.fixture
def m_record_use_case_the_database_refuses(request: pytest.FixtureRequest) -> Iterator[MagicMock]:
    with mock.patch('apps.panel.views.record_meter_reading.RecordMeterReadingUseCase') as use_case:
        use_case.init.return_value.execute.side_effect = request.param
        yield use_case


def test_saved_reading_goes_to_the_use_case_with_a_comma_or_a_point_and_the_page_is_refreshed(
    f_russian_client: Client,
    m_summary_use_case: MagicMock,
    m_record_use_case: MagicMock,
) -> None:
    response = f_russian_client.post('/energy/readings/', POSTED)

    executed = m_record_use_case.init.return_value.execute.call_args.args[0]
    content = response.content.decode()
    assert (
        response.status_code,
        replace(executed, now=NOW),
        'Сохранено. Месяц считается от последних показаний.' in content,
        'id="energy"' in content,
        '<html' in content,
        m_summary_use_case.init.call_count,
    ) == (
        200,
        RecordMeterReadingInputDTO(
            taken_at=TAKEN_AT,
            t1_kwh=Decimal('58290.123'),
            t2_kwh=Decimal('25301.5'),
            note='Нартис',
            now=NOW,
        ),
        True,
        True,
        False,
        1,
    )


def test_reading_the_meter_cannot_have_taken_is_explained_at_its_field(
    f_russian_client: Client,
    m_summary_use_case: MagicMock,
    m_rejecting_record_use_case: MagicMock,
) -> None:
    response = f_russian_client.post('/energy/readings/', POSTED)

    content = response.content.decode()
    assert (
        'Меньше предыдущих показаний: счётчик только прибавляет' in content,
        'value="58290,123"' in content,
        'Сохранено' in content,
        m_summary_use_case.init.call_count,
        m_rejecting_record_use_case.init.call_count,
    ) == (True, True, False, 1, 1)


@pytest.mark.parametrize(
    'm_record_use_case_the_database_refuses',
    [OperationalError('database is locked'), IntegrityError('UNIQUE constraint failed')],
    ids=['locked', 'taken_meanwhile'],
    indirect=True,
)
def test_reading_the_database_refuses_says_it_was_not_saved(
    f_russian_client: Client,
    m_summary_use_case: MagicMock,
    m_record_use_case_the_database_refuses: MagicMock,
) -> None:
    response = f_russian_client.post('/energy/readings/', POSTED)

    assert (
        'Не сохранено: база данных не приняла изменение' in response.content.decode(),
        m_summary_use_case.init.call_count,
        m_record_use_case_the_database_refuses.init.call_count,
    ) == (True, 1, 1)


def test_reading_form_with_an_unreadable_value_reaches_no_use_case(
    f_russian_client: Client,
    m_summary_use_case: MagicMock,
    m_record_use_case: MagicMock,
) -> None:
    response = f_russian_client.post('/energy/readings/', {**POSTED, 't2_kwh': 'много'})

    assert (response.status_code, m_record_use_case.init.call_count, m_summary_use_case.init.call_count) == (200, 0, 1)


def test_reading_requires_login(f_anonymous_client: Client) -> None:
    assert f_anonymous_client.post('/energy/readings/', POSTED).status_code == 302
