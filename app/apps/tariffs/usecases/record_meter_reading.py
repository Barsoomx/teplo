from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

import structlog

from apps.core.domain.errors import SettingsRejectedError
from apps.core.domain.ports import Transaction
from apps.core.domain.settings import SettingProblem
from apps.core.domain.usecases.base import BaseUseCase
from apps.core.services.database_transaction import DatabaseTransaction
from apps.tariffs.domain.energy import kwh
from apps.tariffs.domain.meter import METER_READING, MeterReadingDraft, MeterReadingRecord, reading_problems
from apps.tariffs.domain.ports import JournalWriter, MeterReadingStore
from apps.tariffs.repositories.meter_reading import MeterReadingRepository
from apps.telemetry.repositories.journal import JournalRepository

logger = structlog.get_logger(__name__)

METER_READING_RECORDED = 'meter_reading_recorded'
METER_READING_CORRECTED = 'meter_reading_corrected'
READING_GONE = SettingProblem(field='', code='reading_gone')


@dataclass(frozen=True, kw_only=True)
class RecordMeterReadingInputDTO:
    taken_at: datetime
    t1_kwh: Decimal
    t2_kwh: Decimal
    note: str
    now: datetime
    reading_id: int | None = None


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
        draft = meter_reading_draft(input_dto.taken_at, input_dto.t1_kwh, input_dto.t2_kwh, input_dto.note)
        with self._transaction():
            stored = self._readings.readings_for_update()
            edited = next((reading for reading in stored if reading.id == input_dto.reading_id), None)
            if input_dto.reading_id is not None and edited is None:
                raise SettingsRejectedError((READING_GONE,))

            others = [reading for reading in stored if edited is None or reading.id != edited.id]
            problems = reading_problems(draft, others, input_dto.now)
            if problems:
                raise SettingsRejectedError(problems)

            reading = self._store(draft, edited)
            self._journal.add(
                kind=METER_READING_RECORDED if edited is None else METER_READING_CORRECTED,
                subject=METER_READING,
                payload=reading_payload(reading, edited),
                created_at=input_dto.now,
            )
        logger.info(
            'meter_reading_recorded' if edited is None else 'meter_reading_corrected',
            taken_at=reading.taken_at.isoformat(),
            t1_kwh=str(reading.t1_kwh),
            t2_kwh=str(reading.t2_kwh),
        )
        return RecordMeterReadingOutputDTO(reading=reading)

    def _store(self, draft: MeterReadingDraft, edited: MeterReadingRecord | None) -> MeterReadingRecord:
        if edited is None or edited.id is None:
            return self._readings.add(draft)

        return self._readings.update(edited.id, draft)


def meter_reading_draft(taken_at: datetime, t1: Decimal, t2: Decimal, note: str) -> MeterReadingDraft:
    return MeterReadingDraft(
        taken_at=taken_at.replace(second=0, microsecond=0),
        t1_kwh=kwh(t1),
        t2_kwh=kwh(t2),
        note=note.strip(),
    )


def reading_payload(reading: MeterReadingRecord, previous: MeterReadingRecord | None = None) -> dict[str, object]:
    payload: dict[str, object] = {
        'taken_at': reading.taken_at,
        't1_kwh': reading.t1_kwh,
        't2_kwh': reading.t2_kwh,
        'note': reading.note,
    }
    if previous is not None:
        payload['previous'] = reading_payload(previous)
    return payload
