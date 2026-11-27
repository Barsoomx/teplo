from dataclasses import dataclass
from datetime import datetime

import structlog

from apps.core.domain.ports import Transaction
from apps.core.domain.usecases.base import BaseUseCase
from apps.core.services.database_transaction import DatabaseTransaction
from apps.tariffs.domain.meter import METER_READING, MeterReadingRecord
from apps.tariffs.domain.ports import JournalWriter, MeterReadingStore
from apps.tariffs.repositories.meter_reading import MeterReadingRepository
from apps.tariffs.usecases.record_meter_reading import reading_payload
from apps.telemetry.repositories.journal import JournalRepository

logger = structlog.get_logger(__name__)

METER_READING_DELETED = 'meter_reading_deleted'


@dataclass(frozen=True, kw_only=True)
class DeleteMeterReadingInputDTO:
    reading_id: int
    now: datetime


@dataclass(frozen=True, kw_only=True)
class DeleteMeterReadingOutputDTO:
    deleted: MeterReadingRecord | None


class DeleteMeterReadingUseCase(BaseUseCase[DeleteMeterReadingInputDTO, DeleteMeterReadingOutputDTO]):
    def __init__(self, readings: MeterReadingStore, journal: JournalWriter, transaction: Transaction) -> None:
        super().__init__()
        self._readings = readings
        self._journal = journal
        self._transaction = transaction

    @classmethod
    def init(cls) -> 'DeleteMeterReadingUseCase':
        return cls(readings=MeterReadingRepository(), journal=JournalRepository(), transaction=DatabaseTransaction())

    def _execute(self, input_dto: DeleteMeterReadingInputDTO) -> DeleteMeterReadingOutputDTO:
        with self._transaction():
            stored = self._readings.readings_for_update()
            deleted = next((reading for reading in stored if reading.id == input_dto.reading_id), None)
            if deleted is None:
                return DeleteMeterReadingOutputDTO(deleted=None)

            self._readings.delete(input_dto.reading_id)
            self._journal.add(
                kind=METER_READING_DELETED,
                subject=METER_READING,
                payload=reading_payload(deleted),
                created_at=input_dto.now,
            )
        logger.info('meter_reading_deleted', taken_at=deleted.taken_at.isoformat())
        return DeleteMeterReadingOutputDTO(deleted=deleted)
