from collections.abc import Iterator
from unittest import mock
from unittest.mock import MagicMock

import pytest
from django.test import Client

from apps.tariffs.usecases.get_energy_summary import GetEnergySummaryOutputDTO

pytestmark = pytest.mark.django_db

LAST_READING = {
    'id': 2,
    'taken_at': '2026-11-18T19:59:00+03:00',
    't1_kwh': '58176.154',
    't2_kwh': '25169.259',
    'note': 'Нартис-300',
}


@pytest.fixture
def m_summary_use_case(energy_summary: GetEnergySummaryOutputDTO) -> Iterator[MagicMock]:
    with mock.patch('apps.panel.views.api.v1.energy.GetEnergySummaryUseCase') as use_case:
        use_case.init.return_value.execute.return_value = energy_summary
        yield use_case


def test_energy_api_gives_the_same_month_as_the_page(f_client: Client, m_summary_use_case: MagicMock) -> None:
    response = f_client.get('/api/v1/energy/')

    assert (response.status_code, response.json(), m_summary_use_case.init.call_count) == (
        200,
        {
            'now': '2026-11-27T08:30:00+03:00',
            'schedule': {
                'name': 'Т1 6–10',
                'valid_from': '2026-11-27T00:00:00+03:00',
                't1_price': '10.11',
                't2_price': '4.61',
            },
            'register': 't1',
            'peak_until': '2026-11-27T10:00:00+03:00',
            'voltage': '230.0',
            'readings': [
                LAST_READING,
                {
                    'id': 1,
                    'taken_at': '2026-10-18T20:05:00+03:00',
                    't1_kwh': '58000.000',
                    't2_kwh': '24800.000',
                    'note': '',
                },
            ],
            'since': {
                'reading': LAST_READING,
                'seen': {'t1_kwh': '40.500', 't2_kwh': '120.250', 'cost': '963.80'},
                'coverage': '0.9259',
                'partial_share': '0.0000',
                'shown': {'t1_kwh': '49.410', 't2_kwh': '146.705', 'cost': '1175.84'},
                'meter': {'t1_kwh': '58225.564', 't2_kwh': '25315.964'},
            },
            'calibration': {
                'factor': '1.22',
                'seen_share': '0.82',
                'metered_kwh': '549.413',
                'seen_kwh': '450.000',
                'since': '2026-10-18T20:05:00+03:00',
                'until': '2026-11-18T19:59:00+03:00',
                'coverage': '0.9712',
                'rough': False,
            },
            'calibration_pending': False,
            'forecast': {
                'amount': {'t1_kwh': '160.000', 't2_kwh': '480.000', 'cost': '3830.40'},
                'period_end': '2026-12-18T19:59:00+03:00',
                'basis': 'last_7_days',
            },
            'days': [
                {
                    'day': '2026-11-27',
                    'amount': {'t1_kwh': '2.100', 't2_kwh': '5.000', 'cost': '44.27'},
                    'shown': {'t1_kwh': '2.562', 't2_kwh': '6.100', 'cost': '54.01'},
                    'coverage': '0.9800',
                    'partial_share': '0.0100',
                    'closed': False,
                    'pending': False,
                },
                {
                    'day': '2026-11-26',
                    'amount': {'t1_kwh': '5.500', 't2_kwh': '14.250', 'cost': '121.30'},
                    'shown': {'t1_kwh': '6.710', 't2_kwh': '17.385', 'cost': '147.99'},
                    'coverage': '1.0000',
                    'partial_share': '0.0000',
                    'closed': True,
                    'pending': False,
                },
            ],
            'pending_days': [],
        },
        1,
    )


def test_energy_api_is_read_only(f_client: Client, m_summary_use_case: MagicMock) -> None:
    response = f_client.post('/api/v1/energy/', {'t1_kwh': '1'})

    assert (response.status_code, m_summary_use_case.init.call_count) == (405, 0)


def test_energy_api_requires_login(f_anonymous_client: Client) -> None:
    assert f_anonymous_client.get('/api/v1/energy/').status_code == 403
