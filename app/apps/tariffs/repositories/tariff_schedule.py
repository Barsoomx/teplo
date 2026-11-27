from datetime import datetime

from django.utils import timezone

from apps.tariffs.domain.tariff import PeakInterval, TariffBook, TariffSchedule
from apps.tariffs.models import TariffSchedule as TariffScheduleModel


class TariffScheduleRepository:
    @staticmethod
    def book() -> TariffBook:
        return TariffBook(
            schedules=tuple(
                TariffSchedule(
                    name=schedule.name,
                    valid_from=schedule.valid_from,
                    t1_price=schedule.t1_price,
                    t2_price=schedule.t2_price,
                    peaks=tuple(PeakInterval(start=peak.start, end=peak.end) for peak in schedule.peaks.all()),
                )
                for schedule in TariffScheduleModel.objects.prefetch_related('peaks')
            ),
            zone=timezone.get_current_timezone(),
        )

    @staticmethod
    def peak_until(now: datetime) -> datetime | None:
        return TariffScheduleRepository.book().peak_until(now)
