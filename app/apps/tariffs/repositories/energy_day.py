from datetime import date

from apps.tariffs.domain.energy import EnergyAmount, EnergyTally, kwh, rubles
from apps.tariffs.domain.ports import EnergyDayRecord
from apps.tariffs.models import EnergyDay


class EnergyDayRepository:
    @staticmethod
    def days(first: date, last: date) -> dict[date, EnergyDayRecord]:
        return {day.day: _record(day) for day in EnergyDay.objects.filter(day__gte=first, day__lte=last)}

    @staticmethod
    def save(record: EnergyDayRecord) -> None:
        amount = record.tally.amount
        EnergyDay.objects.update_or_create(
            day=record.day,
            defaults={
                't1_kwh': kwh(amount.t1_kwh),
                't2_kwh': kwh(amount.t2_kwh),
                'cost': rubles(amount.cost),
                'covered_minutes': record.tally.covered_minutes,
                'span_minutes': record.tally.span_minutes,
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
        ),
        basis=day.basis,
        closed=day.closed,
        computed_at=day.computed_at,
    )
