from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from apps.tariffs.domain.energy import NO_HOURS, EnergyAmount, EnergyTally
from apps.tariffs.domain.ports import EnergyDayRecord
from apps.tariffs.factories import EnergyDayFactory
from apps.tariffs.models import EnergyDay
from apps.tariffs.repositories.energy_day import EnergyDayRepository

pytestmark = pytest.mark.django_db

DAY = date(2026, 11, 20)
COMPUTED_AT = datetime(2026, 11, 21, 0, 15, tzinfo=UTC)


@pytest.fixture
def open_day() -> None:
    EnergyDayFactory.create(day=DAY, closed=False, covered_minutes=600, span_minutes=600)


@pytest.mark.usefixtures('open_day')
def test_saving_a_day_rounds_it_and_replaces_the_row_of_that_day() -> None:
    EnergyDayRepository.save(
        EnergyDayRecord(
            day=DAY,
            tally=EnergyTally(
                amount=EnergyAmount(t1_kwh=Decimal('20.12345'), t2_kwh=Decimal('35.5'), cost=Decimal('367.1234')),
                covered_minutes=1430,
                span_minutes=1440,
                partial_minutes=6,
                hourly=(Decimal('2.12345'), *NO_HOURS[1:]),
            ),
            basis='3f2a',
            closed=True,
            computed_at=COMPUTED_AT,
        ),
    )

    assert (EnergyDay.objects.count(), EnergyDayRepository.days(DAY, DAY)) == (
        1,
        {
            DAY: EnergyDayRecord(
                day=DAY,
                tally=EnergyTally(
                    amount=EnergyAmount(t1_kwh=Decimal('20.123'), t2_kwh=Decimal('35.500'), cost=Decimal('367.12')),
                    covered_minutes=1430,
                    span_minutes=1440,
                    partial_minutes=6,
                    hourly=(Decimal('2.123'), *NO_HOURS[1:]),
                ),
                basis='3f2a',
                closed=True,
                computed_at=COMPUTED_AT,
            ),
        },
    )
