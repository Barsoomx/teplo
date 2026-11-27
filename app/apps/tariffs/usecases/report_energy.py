from dataclasses import dataclass
from datetime import date, datetime, timedelta

import structlog
from django.utils import timezone

from apps.core.domain.events import EventDispatcher, event_dispatcher
from apps.core.domain.usecases.base import BaseUseCase
from apps.tariffs.domain.events import EnergyReported
from apps.tariffs.domain.ports import EnergyReportStore, MeterReadingStore
from apps.tariffs.domain.report import EnergyReport
from apps.tariffs.repositories.energy_report import EnergyReportRepository
from apps.tariffs.repositories.meter_reading import MeterReadingRepository
from apps.tariffs.services.energy_figures import (
    NO_CORRECTION,
    calibration_between,
    energy_since,
    first_day,
    month_forecast,
)
from apps.tariffs.services.energy_ledger import EnergyLedgers

logger = structlog.get_logger(__name__)


@dataclass(frozen=True, kw_only=True)
class ReportEnergyInputDTO:
    now: datetime
    clock_trusted: bool


@dataclass(frozen=True, kw_only=True)
class ReportEnergyOutputDTO:
    report: EnergyReport | None


class ReportEnergyUseCase(BaseUseCase[ReportEnergyInputDTO, ReportEnergyOutputDTO]):
    def __init__(
        self,
        reports: EnergyReportStore,
        readings: MeterReadingStore,
        ledgers: EnergyLedgers,
        dispatcher: EventDispatcher = event_dispatcher,
    ) -> None:
        super().__init__(dispatcher=dispatcher)
        self._reports = reports
        self._readings = readings
        self._ledgers = ledgers

    @classmethod
    def init(cls) -> 'ReportEnergyUseCase':
        return cls(reports=EnergyReportRepository(), readings=MeterReadingRepository(), ledgers=EnergyLedgers.init())

    def _execute(self, input_dto: ReportEnergyInputDTO) -> ReportEnergyOutputDTO:
        now = timezone.localtime(input_dto.now)
        if not input_dto.clock_trusted or not self._reports.schedule().due(now):
            return ReportEnergyOutputDTO(report=None)

        day = now.date() - timedelta(days=1)
        readings = self._readings.readings()
        last = readings[-1] if readings else None
        previous = readings[-2] if len(readings) > 1 else None
        ledger = self._ledgers.open(first_day(now, previous, last), now.date())
        if ledger.first_day is None or day < ledger.first_day:
            return self._skip(now, day)

        record = ledger.stored(day)
        if record is None or not ledger.settled(record):
            return ReportEnergyOutputDTO(report=None)

        if record.tally.covered_minutes == 0:
            return self._skip(now, day)

        calibration, _ = calibration_between(ledger, previous, last)
        factor = NO_CORRECTION if calibration is None else calibration.factor
        since = None if last is None else energy_since(ledger, last, now, factor)
        if ledger.pending:
            return ReportEnergyOutputDTO(report=None)

        report = EnergyReport(
            day=day,
            amount=record.tally.amount.scaled(factor).rounded(),
            corrected=calibration is not None,
            coverage=record.tally.coverage,
            since=None if since is None else since.reading.taken_at,
            since_cost=None if since is None else since.shown.cost,
            forecast=None if last is None or since is None else month_forecast(ledger, last, since, now, factor),
        )
        self._reports.mark_reported(now.date())
        self._event_store.add_event(EnergyReported(report=report, occurred_at=input_dto.now))
        logger.info(
            'energy_reported',
            day=day.isoformat(),
            kwh=str(report.amount.total_kwh),
            cost=str(report.amount.cost),
            corrected=report.corrected,
        )
        return ReportEnergyOutputDTO(report=report)

    def _skip(self, now: datetime, day: date) -> ReportEnergyOutputDTO:
        self._reports.mark_reported(now.date())
        logger.info(
            'energy_report_skipped',
            day=day.isoformat(),
            reason='no_data',
        )
        return ReportEnergyOutputDTO(report=None)
