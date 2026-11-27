from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

import structlog

from apps.core.domain.errors import SettingsRejectedError
from apps.core.domain.ports import Transaction
from apps.core.domain.usecases.base import BaseUseCase
from apps.core.services.database_transaction import DatabaseTransaction
from apps.tariffs.domain.energy import kwh
from apps.tariffs.domain.meter import METER_READING, MeterReadingDraft, MeterReadingRecord, reading_problems
from apps.tariffs.domain.ports import JournalWriter, MeterReadingStore
from apps.tariffs.repositories.meter_reading import MeterReadingRepository
from apps.telemetry.repositories.journal import JournalRepository

logger = structlog.get_logger(__name__)

METER_READING_RECORDED = 'meter_reading_recorded'


@dataclass(frozen=True, kw_only=True)
class RecordMeterReadingInputDTO:
    taken_at: datetime
    t1_kwh: Decimal
    t2_kwh: Decimal
    note: str
    now: datetime


@dataclass(frozen=True, kw_only=True)
class RecordMeterReadingOutputDTO:
    reading: MeterReadingRecord


class RecordMeterReadingUseCase(BaseUseCase[RecordMeterReadingInputDTO, RecordMeterReadingOutputDTO]):
    def __init__(self, readings: MeterReadingStore, journal: JournalWriter, transaction: Transaction) -> None:
        super().__init__()
        self._readings = readings
        self._journal = journal
        self._transaction = transaction

    @classmethod
    def init(cls) -> 'RecordMeterReadingUseCase':
        return cls(readings=MeterReadingRepository(), journal=JournalRepository(), transaction=DatabaseTransaction())

    def _execute(self, input_dto: RecordMeterReadingInputDTO) -> RecordMeterReadingOutputDTO:
        draft = MeterReadingDraft(
            taken_at=input_dto.taken_at.replace(second=0, microsecond=0),
            t1_kwh=kwh(input_dto.t1_kwh),
            t2_kwh=kwh(input_dto.t2_kwh),
            note=input_dto.note.strip(),
        )
        with self._transaction():
            problems = reading_problems(draft, self._readings.readings_for_update(), input_dto.now)
            if problems:
                raise SettingsRejectedError(problems)

            reading = self._readings.add(draft)
            self._journal.add(
                kind=METER_READING_RECORDED,
                subject=METER_READING,
                payload={
                    'taken_at': reading.taken_at,
                    't1_kwh': reading.t1_kwh,
                    't2_kwh': reading.t2_kwh,
                    'note': reading.note,
                },
                created_at=input_dto.now,
            )
        logger.info(
            'meter_reading_recorded',
            taken_at=reading.taken_at.isoformat(),
            t1_kwh=str(reading.t1_kwh),
            t2_kwh=str(reading.t2_kwh),
        )
        return RecordMeterReadingOutputDTO(reading=reading)
