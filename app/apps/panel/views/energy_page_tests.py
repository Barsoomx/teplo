from collections.abc import Iterator
from dataclasses import replace
from unittest import mock
from unittest.mock import MagicMock

import pytest
from django.test import Client
from freezegun import freeze_time

from apps.tariffs.usecases.get_energy_summary import GetEnergySummaryOutputDTO

pytestmark = pytest.mark.django_db


@pytest.fixture
def m_summary_use_case(energy_summary: GetEnergySummaryOutputDTO) -> Iterator[MagicMock]:
    with mock.patch('apps.panel.views.energy_page.GetEnergySummaryUseCase') as use_case:
        use_case.init.return_value.execute.return_value = energy_summary
        yield use_case


@pytest.fixture
def m_first_reading_summary_use_case(energy_summary: GetEnergySummaryOutputDTO) -> Iterator[MagicMock]:
    with mock.patch('apps.panel.views.energy_page.GetEnergySummaryUseCase') as use_case:
        use_case.init.return_value.execute.return_value = replace(energy_summary, calibration=None, forecast=None)
        yield use_case


@pytest.fixture
def m_unread_summary_use_case(energy_summary: GetEnergySummaryOutputDTO) -> Iterator[MagicMock]:
    with mock.patch('apps.panel.views.energy_page.GetEnergySummaryUseCase') as use_case:
        use_case.init.return_value.execute.return_value = replace(
            energy_summary,
            schedule=None,
            register=None,
            peak_until=None,
            readings=(),
            since=None,
            calibration=None,
            forecast=None,
            days=(),
        )
        yield use_case


@freeze_time('2026-11-27T05:30:00Z')
def test_energy_page_shows_the_month_since_the_readings_the_correction_the_forecast_and_the_days(
    f_russian_client: Client,
    m_summary_use_case: MagicMock,
) -> None:
    response = f_russian_client.get('/energy/')

    content = response.content.decode()
    assert (
        response.status_code,
        [
            text in content
            for text in (
                'Тариф «Т1 6–10»: Т1 10,11 ₽/кВт·ч, Т2 4,61 ₽/кВт·ч. Сейчас Т1 до 10:00.',
                'С показаний 18 ноября 19:59',
                '49,4 кВт·ч',
                '146,7 кВт·ч',
                '1\xa0176 ₽',
                'Счётчик сейчас, по оценке teplo: Т1 58\xa0225,6, Т2 25\xa0316,0 кВт·ч',
                'Прогноз на месяц до 18 декабря: 3\xa0830 ₽ (Т1 160 кВт·ч, Т2 480 кВт·ч)',
                'по среднему за последние 7 дней',
                'teplo видит 82% счётчика, поправка ×1,22',
                'teplo знает ток 93% минут с тех пор',
                '18 ноября 2026 19:59: Т1 58\xa0176,154, Т2 25\xa0169,259 кВт·ч · Нартис-300',
                '27 ноября <span class="settings-hint">пока</span>',
                'value="2026-11-27T08:30"',
                'name="csrfmiddlewaretoken"',
                'hx-post="/energy/readings/"',
                'при 230 В',
                'href="/energy/" aria-current="page"',
            )
        ],
        m_summary_use_case.init.call_count,
    ) == (200, [True] * 17, 1)


def test_energy_page_after_the_first_readings_says_when_the_correction_comes(
    f_russian_client: Client,
    m_first_reading_summary_use_case: MagicMock,
) -> None:
    response = f_russian_client.get('/energy/')

    content = response.content.decode()
    assert (
        'Поправка появится после второй передачи показаний' in content,
        'Прогноз' in content,
        m_first_reading_summary_use_case.init.call_count,
    ) == (True, False, 1)


def test_energy_page_without_readings_or_a_tariff_asks_for_both(
    f_russian_client: Client,
    m_unread_summary_use_case: MagicMock,
) -> None:
    response = f_russian_client.get('/energy/')

    content = response.content.decode()
    assert (
        'Тарифа пока нет' in content,
        'Введите показания счётчика ниже' in content,
        'energy-log' in content,
        m_unread_summary_use_case.init.call_count,
    ) == (True, True, False, 1)


def test_energy_page_redirects_anonymous_to_login(f_anonymous_client: Client) -> None:
    response = f_anonymous_client.get('/energy/')

    assert (response.status_code, response['Location']) == (302, '/login/?next=/energy/')
