from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from apps.core.stubs import TransactionStub
from apps.tariffs.domain.meter import MeterReadingRecord
from apps.tariffs.stubs import MeterReadingStoreStub
from apps.tariffs.usecases.delete_meter_reading import (
    DeleteMeterReadingInputDTO,
    DeleteMeterReadingOutputDTO,
    DeleteMeterReadingUseCase,
)
from apps.telemetry.stubs import JournalWriterStub

MOSCOW = ZoneInfo('Europe/Moscow')
READING = MeterReadingRecord(
    id=1,
    taken_at=datetime(2026, 11, 18, 19, 59, tzinfo=MOSCOW),
    t1_kwh=Decimal('58176.154'),
    t2_kwh=Decimal('25169.259'),
    note='Нартис-300',
)
NOW = datetime(2026, 11, 27, 9, 0, tzinfo=MOSCOW)


@pytest.fixture
def f_readings() -> MeterReadingStoreStub:
    return MeterReadingStoreStub(readings=[READING])


@pytest.fixture
def f_journal() -> JournalWriterStub:
    return JournalWriterStub(errors=())


@pytest.fixture
def f_use_case(f_readings: MeterReadingStoreStub, f_journal: JournalWriterStub) -> DeleteMeterReadingUseCase:
    return DeleteMeterReadingUseCase(
        readings=f_readings, journal=f_journal, transaction=TransactionStub(meanwhile=None)
    )


def test_deleted_reading_is_journaled_with_its_values(
    f_use_case: DeleteMeterReadingUseCase,
    f_readings: MeterReadingStoreStub,
    f_journal: JournalWriterStub,
) -> None:
    output = f_use_case.execute(DeleteMeterReadingInputDTO(reading_id=1, now=NOW))

    assert (output, f_readings.readings(), f_journal.lines) == (
        DeleteMeterReadingOutputDTO(deleted=READING),
        [],
        [
            (
                'meter_reading_deleted',
                'meter_reading',
                {
                    'taken_at': READING.taken_at,
                    't1_kwh': READING.t1_kwh,
                    't2_kwh': READING.t2_kwh,
                    'note': 'Нартис-300',
                },
                NOW,
            ),
        ],
    )


def test_deleting_a_reading_already_gone_journals_nothing(
    f_use_case: DeleteMeterReadingUseCase,
    f_journal: JournalWriterStub,
) -> None:
    output = f_use_case.execute(DeleteMeterReadingInputDTO(reading_id=9, now=NOW))

    assert (output, f_journal.lines) == (DeleteMeterReadingOutputDTO(deleted=None), [])
