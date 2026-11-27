from datetime import date
from decimal import Decimal, InvalidOperation

from apps.tariffs.domain.energy import HOURS, NO_HOURS, EnergyAmount, EnergyTally, kwh, rubles
from apps.tariffs.domain.ports import EnergyDayRecord
from apps.tariffs.models import EnergyDay


class EnergyDayRepository:
    @staticmethod
    def days(first: date, last: date) -> dict[date, EnergyDayRecord]:
        return {day.day: _record(day) for day in EnergyDay.objects.filter(day__gte=first, day__lte=last)}

    @staticmethod
    def save(record: EnergyDayRecord) -> None:
        tally = record.tally
        EnergyDay.objects.update_or_create(
            day=record.day,
            defaults={
                't1_kwh': kwh(tally.amount.t1_kwh),
                't2_kwh': kwh(tally.amount.t2_kwh),
                'cost': rubles(tally.amount.cost),
                'covered_minutes': tally.covered_minutes,
                'partial_minutes': tally.partial_minutes,
                'span_minutes': tally.span_minutes,
                'hourly': [str(kwh(hour)) for hour in tally.hourly],
                'basis': record.basis,
                'closed': record.closed,
                'computed_at': record.computed_at,
            },
        )


def _record(day: EnergyDay) -> EnergyDayRecord:
    return EnergyDayRecord(
        day=day.day,
        tally=EnergyTally(
            amount=EnergyAmount(t1_kwh=day.t1_kwh, t2_kwh=day.t2_kwh, cost=day.cost),
            covered_minutes=day.covered_minutes,
            span_minutes=day.span_minutes,
            partial_minutes=day.partial_minutes,
            hourly=_hours(day.hourly),
        ),
        basis=day.basis,
        closed=day.closed,
        computed_at=day.computed_at,
    )


def _hours(stored: object) -> tuple[Decimal, ...]:
    if not isinstance(stored, list) or len(stored) != HOURS:
        return NO_HOURS

    try:
        return tuple(Decimal(str(value)) for value in stored)
    except InvalidOperation:
        return NO_HOURS
