from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from apps.core.domain.errors import SettingsRejectedError
from apps.core.domain.settings import SettingProblem
from apps.core.stubs import TransactionStub
from apps.tariffs.domain.meter import MeterReadingRecord
from apps.tariffs.stubs import MeterReadingStoreStub
from apps.tariffs.usecases.record_meter_reading import (
    RecordMeterReadingInputDTO,
    RecordMeterReadingOutputDTO,
    RecordMeterReadingUseCase,
)
from apps.telemetry.stubs import JournalWriterStub

MOSCOW = ZoneInfo('Europe/Moscow')
LAST = MeterReadingRecord(
    id=1,
    taken_at=datetime(2026, 11, 18, 19, 59, tzinfo=MOSCOW),
    t1_kwh=Decimal('58176.154'),
    t2_kwh=Decimal('25169.259'),
    note='',
)
NOW = datetime(2026, 11, 27, 9, 0, tzinfo=MOSCOW)
TAKEN_AT = datetime(2026, 11, 27, 8, 30, tzinfo=MOSCOW)


@pytest.fixture
def f_readings() -> MeterReadingStoreStub:
    return MeterReadingStoreStub(readings=[LAST])


@pytest.fixture
def f_journal() -> JournalWriterStub:
    return JournalWriterStub(errors=())


@pytest.fixture
def f_transaction() -> TransactionStub:
    return TransactionStub(meanwhile=None)


@pytest.fixture
def f_use_case(
    f_readings: MeterReadingStoreStub,
    f_journal: JournalWriterStub,
    f_transaction: TransactionStub,
) -> RecordMeterReadingUseCase:
    return RecordMeterReadingUseCase(readings=f_readings, journal=f_journal, transaction=f_transaction)


def test_reading_is_stored_and_journaled_in_one_transaction_after_the_readings_are_locked(
    f_use_case: RecordMeterReadingUseCase,
    f_readings: MeterReadingStoreStub,
    f_journal: JournalWriterStub,
    f_transaction: TransactionStub,
) -> None:
    output = f_use_case.execute(
        RecordMeterReadingInputDTO(
            taken_at=TAKEN_AT.replace(second=41),
            t1_kwh=Decimal('58290.1234'),
            t2_kwh=Decimal('25301.5'),
            note='  Нартис ',
            now=NOW,
        ),
    )

    reading = MeterReadingRecord(
        id=2,
        taken_at=TAKEN_AT,
        t1_kwh=Decimal('58290.123'),
        t2_kwh=Decimal('25301.500'),
        note='Нартис',
    )
    assert (output, f_readings.locked, f_journal.lines, f_transaction.outcomes) == (
        RecordMeterReadingOutputDTO(reading=reading),
        1,
        [
            (
                'meter_reading_recorded',
                'meter_reading',
                {
                    'taken_at': TAKEN_AT,
                    't1_kwh': Decimal('58290.123'),
                    't2_kwh': Decimal('25301.500'),
                    'note': 'Нартис',
                },
                NOW,
            ),
        ],
        ['committed'],
    )


def test_reading_below_the_last_one_is_refused_and_nothing_is_written(
    f_use_case: RecordMeterReadingUseCase,
    f_readings: MeterReadingStoreStub,
    f_journal: JournalWriterStub,
    f_transaction: TransactionStub,
) -> None:
    with pytest.raises(SettingsRejectedError) as refused:
        f_use_case.execute(
            RecordMeterReadingInputDTO(
                taken_at=TAKEN_AT,
                t1_kwh=Decimal('58100.000'),
                t2_kwh=Decimal('25301.500'),
                note='',
                now=NOW,
            ),
        )

    assert (refused.value.problems, f_readings.readings(), f_journal.lines, f_transaction.outcomes) == (
        (SettingProblem(field='t1_kwh', code='below_previous_reading'),),
        [LAST],
        [],
        ['rolled_back'],
    )


def test_corrected_reading_is_checked_against_the_others_and_journaled_with_what_it_was(
    f_use_case: RecordMeterReadingUseCase,
    f_readings: MeterReadingStoreStub,
    f_journal: JournalWriterStub,
) -> None:
    f_use_case.execute(
        RecordMeterReadingInputDTO(
            taken_at=LAST.taken_at,
            t1_kwh=Decimal('58170.000'),
            t2_kwh=Decimal('25169.259'),
            note='исправлено',
            now=NOW,
            reading_id=1,
        ),
    )

    corrected = MeterReadingRecord(
        id=1,
        taken_at=LAST.taken_at,
        t1_kwh=Decimal('58170.000'),
        t2_kwh=Decimal('25169.259'),
        note='исправлено',
    )
    assert (f_readings.readings(), f_journal.lines) == (
        [corrected],
        [
            (
                'meter_reading_corrected',
                'meter_reading',
                {
                    'taken_at': LAST.taken_at,
                    't1_kwh': Decimal('58170.000'),
                    't2_kwh': Decimal('25169.259'),
                    'note': 'исправлено',
                    'previous': {
                        'taken_at': LAST.taken_at,
                        't1_kwh': Decimal('58176.154'),
                        't2_kwh': Decimal('25169.259'),
                        'note': '',
                    },
                },
                NOW,
            ),
        ],
    )


def test_correction_of_a_reading_deleted_meanwhile_is_refused(
    f_use_case: RecordMeterReadingUseCase,
    f_journal: JournalWriterStub,
) -> None:
    with pytest.raises(SettingsRejectedError) as refused:
        f_use_case.execute(
            RecordMeterReadingInputDTO(
                taken_at=TAKEN_AT,
                t1_kwh=Decimal('58300.000'),
                t2_kwh=Decimal('25301.500'),
                note='',
                now=NOW,
                reading_id=7,
            ),
        )

    assert (refused.value.problems, f_journal.lines) == ((SettingProblem(field='', code='reading_gone'),), [])
