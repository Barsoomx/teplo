from datetime import UTC, datetime, time
from decimal import Decimal

import factory

from apps.tariffs.models import EnergyDay, EnergyReportSettings, MeterReading, TariffPeak, TariffSchedule


class TariffScheduleFactory(factory.django.DjangoModelFactory):
    name = factory.Sequence(lambda n: f'Schedule {n}')
    valid_from = factory.Sequence(lambda n: datetime(2026, 1, 1 + n, tzinfo=UTC))
    t1_price = Decimal('10.11')
    t2_price = Decimal('4.61')

    class Meta:
        model = TariffSchedule


class TariffPeakFactory(factory.django.DjangoModelFactory):
    schedule = factory.SubFactory(TariffScheduleFactory)
    start = time(6)
    end = time(10)

    class Meta:
        model = TariffPeak


class MeterReadingFactory(factory.django.DjangoModelFactory):
    taken_at = factory.Sequence(lambda n: datetime(2026, 11, 1 + n, 16, 59, tzinfo=UTC))
    t1_kwh = Decimal('58176.154')
    t2_kwh = Decimal('25169.259')

    class Meta:
        model = MeterReading


class EnergyDayFactory(factory.django.DjangoModelFactory):
    day = factory.Sequence(lambda n: datetime(2026, 11, 1 + n, tzinfo=UTC).date())
    t1_kwh = Decimal('10.000')
    t2_kwh = Decimal('30.000')
    cost = Decimal('239.40')
    covered_minutes = 1440
    span_minutes = 1440
    basis = 'basis'
    closed = True
    computed_at = factory.LazyFunction(lambda: datetime(2026, 11, 27, 9, 0, tzinfo=UTC))

    class Meta:
        model = EnergyDay


class EnergyReportSettingsFactory(factory.django.DjangoModelFactory):
    daily_report_live = True
    report_at = time(10, 5)

    class Meta:
        model = EnergyReportSettings
