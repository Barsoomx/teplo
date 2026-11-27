from bisect import bisect_right
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, tzinfo
from decimal import Decimal
from enum import StrEnum
from itertools import pairwise

MIDNIGHT = time(0)
DAY = timedelta(days=1)
PEAK_HORIZON = timedelta(days=2)


class Register(StrEnum):
    T1 = 't1'
    T2 = 't2'


@dataclass(frozen=True, kw_only=True)
class PeakInterval:
    start: time
    end: time

    def contains(self, at: time) -> bool:
        return self.start <= at and (self.end == MIDNIGHT or at < self.end)

    def bounds_on(self, day: date, zone: tzinfo) -> tuple[datetime, datetime]:
        end_day = day + DAY if self.end == MIDNIGHT else day
        return datetime.combine(day, self.start, tzinfo=zone), datetime.combine(end_day, self.end, tzinfo=zone)


@dataclass(frozen=True, kw_only=True)
class TariffSchedule:
    name: str
    valid_from: datetime
    t1_price: Decimal
    t2_price: Decimal
    peaks: tuple[PeakInterval, ...]

    def register_at(self, at: time) -> Register:
        return Register.T1 if any(peak.contains(at) for peak in self.peaks) else Register.T2

    def price(self, register: Register) -> Decimal:
        return self.t1_price if register is Register.T1 else self.t2_price


@dataclass(frozen=True, kw_only=True)
class PeakSpan:
    until: datetime | None


@dataclass(frozen=True, kw_only=True)
class TariffSegment:
    start: datetime
    end: datetime
    register: Register
    price: Decimal | None


class SegmentIndex:
    def __init__(self, segments: Sequence[TariffSegment], starts: Sequence[datetime]) -> None:
        self._segments = segments
        self._starts = starts

    @classmethod
    def init(cls, segments: Sequence[TariffSegment]) -> 'SegmentIndex':
        return cls(segments=segments, starts=[segment.start for segment in segments])

    def at(self, moment: datetime) -> TariffSegment | None:
        position = bisect_right(self._starts, moment) - 1
        if position < 0:
            return None

        segment = self._segments[position]
        return segment if moment < segment.end else None


@dataclass(frozen=True, kw_only=True)
class TariffBook:
    schedules: tuple[TariffSchedule, ...]
    zone: tzinfo

    def schedule_at(self, moment: datetime) -> TariffSchedule | None:
        in_force = [schedule for schedule in self.schedules if schedule.valid_from <= moment]
        return max(in_force, key=lambda schedule: schedule.valid_from, default=None)

    def register_at(self, moment: datetime) -> Register | None:
        schedule = self.schedule_at(moment)
        if schedule is None:
            return None

        return schedule.register_at(moment.astimezone(self.zone).time())

    def segments(self, start: datetime, end: datetime) -> tuple[TariffSegment, ...]:
        if end <= start:
            return ()

        segments: list[TariffSegment] = []
        for low, high in pairwise(sorted(self._boundaries(start, end))):
            schedule = self.schedule_at(low)
            register = Register.T2 if schedule is None else schedule.register_at(low.astimezone(self.zone).time())
            price = None if schedule is None else schedule.price(register)
            previous = segments[-1] if segments else None
            if previous is not None and previous.register is register and previous.price == price:
                segments[-1] = TariffSegment(start=previous.start, end=high, register=register, price=price)
            else:
                segments.append(TariffSegment(start=low, end=high, register=register, price=price))
        return tuple(segments)

    def peak_at(self, moment: datetime) -> 'PeakSpan | None':
        if self.register_at(moment) is not Register.T1:
            return None

        for segment in self.segments(moment, moment + PEAK_HORIZON):
            if segment.register is not Register.T1 or segment.price is None:
                return PeakSpan(until=segment.start)

        return PeakSpan(until=None)

    def peak_until(self, moment: datetime) -> datetime | None:
        span = self.peak_at(moment)
        return None if span is None else span.until

    def schedules_between(self, start: datetime, end: datetime) -> tuple[TariffSchedule, ...]:
        first = self.schedule_at(start)
        later = sorted(
            (schedule for schedule in self.schedules if start < schedule.valid_from < end),
            key=lambda schedule: schedule.valid_from,
        )
        return tuple(later) if first is None else (first, *later)

    def _boundaries(self, start: datetime, end: datetime) -> set[datetime]:
        boundaries = {start, end}
        boundaries.update(schedule.valid_from for schedule in self.schedules if start < schedule.valid_from < end)
        for day in local_days(start - DAY, end, self.zone):
            for schedule in self.schedules:
                boundaries.update(_inside(_peak_bounds(schedule.peaks, day, self.zone), start, end))
        return boundaries


def _peak_bounds(peaks: Iterable[PeakInterval], day: date, zone: tzinfo) -> list[datetime]:
    return [bound for peak in peaks for bound in peak.bounds_on(day, zone)]


def _inside(moments: Iterable[datetime], start: datetime, end: datetime) -> list[datetime]:
    return [moment for moment in moments if start < moment < end]


def local_days(start: datetime, end: datetime, zone: tzinfo) -> list[date]:
    first = start.astimezone(zone).date()
    last = end.astimezone(zone).date()
    return [first + offset * DAY for offset in range((last - first).days + 1)]


def day_start(day: date, zone: tzinfo) -> datetime:
    return datetime.combine(day, MIDNIGHT, tzinfo=zone)
