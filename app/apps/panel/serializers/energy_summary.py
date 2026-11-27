from rest_framework import serializers


def kwh_field() -> serializers.DecimalField:
    return serializers.DecimalField(max_digits=None, decimal_places=3)


def rubles_field() -> serializers.DecimalField:
    return serializers.DecimalField(max_digits=None, decimal_places=2)


class EnergyAmountSerializer(serializers.Serializer):
    t1_kwh = kwh_field()
    t2_kwh = kwh_field()
    cost = rubles_field()


class MeterValuesSerializer(serializers.Serializer):
    t1_kwh = kwh_field()
    t2_kwh = kwh_field()


class MeterReadingSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    taken_at = serializers.DateTimeField()
    t1_kwh = kwh_field()
    t2_kwh = kwh_field()
    note = serializers.CharField()


class TariffScheduleSerializer(serializers.Serializer):
    name = serializers.CharField()
    valid_from = serializers.DateTimeField()
    t1_price = rubles_field()
    t2_price = rubles_field()


class EnergySinceSerializer(serializers.Serializer):
    reading = MeterReadingSerializer()
    seen = EnergyAmountSerializer(source='seen.amount')
    coverage = serializers.DecimalField(max_digits=None, decimal_places=4, source='seen.coverage', allow_null=True)
    partial_share = serializers.DecimalField(
        max_digits=None,
        decimal_places=4,
        source='seen.partial_share',
        allow_null=True,
    )
    shown = EnergyAmountSerializer()
    meter = MeterValuesSerializer()


class CalibrationSerializer(serializers.Serializer):
    factor = rubles_field()
    seen_share = rubles_field()
    metered_kwh = kwh_field()
    seen_kwh = kwh_field()
    since = serializers.DateTimeField()
    until = serializers.DateTimeField()
    coverage = serializers.DecimalField(max_digits=None, decimal_places=4, allow_null=True)
    rough = serializers.BooleanField()


class EnergyForecastSerializer(serializers.Serializer):
    amount = EnergyAmountSerializer()
    period_end = serializers.DateTimeField()
    basis = serializers.CharField()


class EnergyDaySerializer(serializers.Serializer):
    day = serializers.DateField()
    amount = EnergyAmountSerializer()
    shown = EnergyAmountSerializer(allow_null=True)
    coverage = serializers.DecimalField(max_digits=None, decimal_places=4, allow_null=True)
    partial_share = serializers.DecimalField(max_digits=None, decimal_places=4, allow_null=True)
    closed = serializers.BooleanField()
    pending = serializers.BooleanField()


class EnergySummarySerializer(serializers.Serializer):
    now = serializers.DateTimeField()
    schedule = TariffScheduleSerializer(allow_null=True)
    register = serializers.CharField(allow_null=True)
    peak_until = serializers.DateTimeField(allow_null=True)
    voltage = serializers.DecimalField(max_digits=None, decimal_places=1)
    readings = MeterReadingSerializer(many=True)
    since = EnergySinceSerializer(allow_null=True)
    calibration = CalibrationSerializer(allow_null=True)
    calibration_pending = serializers.BooleanField()
    forecast = EnergyForecastSerializer(allow_null=True)
    days = EnergyDaySerializer(many=True)
    pending_days = serializers.ListField(child=serializers.DateField())
