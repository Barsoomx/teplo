from datetime import UTC, datetime
from decimal import Decimal

import pytest

from apps.tariffs.domain.meter import MeterReadingDraft, MeterReadingRecord
from apps.tariffs.factories import MeterReadingFactory
from apps.tariffs.repositories.meter_reading import MeterReadingRepository

pytestmark = pytest.mark.django_db

EARLIER = datetime(2026, 10, 18, 16, 59, tzinfo=UTC)
LATER = datetime(2026, 11, 18, 16, 59, tzinfo=UTC)


@pytest.fixture
def stored_readings() -> None:
    MeterReadingFactory.create(taken_at=LATER, t1_kwh=Decimal('58176.154'), t2_kwh=Decimal('25169.259'))
    MeterReadingFactory.create(taken_at=EARLIER, t1_kwh=Decimal('58000.000'), t2_kwh=Decimal('25000.000'))


@pytest.mark.usefixtures('stored_readings')
def test_readings_are_read_oldest_first() -> None:
    assert [reading.taken_at for reading in MeterReadingRepository.readings_for_update()] == [EARLIER, LATER]


def test_added_reading_is_stored_as_given() -> None:
    reading = MeterReadingRepository.add(
        MeterReadingDraft(taken_at=LATER, t1_kwh=Decimal('58176.154'), t2_kwh=Decimal('25169.259'), note='Нартис'),
    )

    assert (
        MeterReadingRepository.readings()
        == [reading]
        == [
            MeterReadingRecord(
                id=reading.id,
                taken_at=LATER,
                t1_kwh=Decimal('58176.154'),
                t2_kwh=Decimal('25169.259'),
                note='Нартис',
            ),
        ]
    )
