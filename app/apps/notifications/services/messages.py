from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation

from django.template.defaultfilters import floatformat
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.translation import gettext, gettext_lazy

from apps.devices.domain.kinds import DeviceKind
from apps.notifications.domain.alerts import AlertKind, AlertTransition
from apps.notifications.domain.outage import Outage
from apps.tariffs.domain.meter import ForecastBasis
from apps.tariffs.domain.report import EnergyReport

DEVICE_LOST = {
    DeviceKind.THERMOSTAT: gettext_lazy('%(name)s: no connection to the thermostat since %(since)s'),
    DeviceKind.PLUG: gettext_lazy('%(name)s: no connection to the plug since %(since)s'),
    DeviceKind.TEMPERATURE_SENSOR: gettext_lazy('%(name)s: no connection to the sensor since %(since)s'),
}
ANY_DEVICE_LOST = gettext_lazy('%(name)s: no connection since %(since)s')
UNDATED_DEVICE_LOST = {
    DeviceKind.THERMOSTAT: gettext_lazy('%(name)s: no connection to the thermostat'),
    DeviceKind.PLUG: gettext_lazy('%(name)s: no connection to the plug'),
    DeviceKind.TEMPERATURE_SENSOR: gettext_lazy('%(name)s: no connection to the sensor'),
}
ANY_UNDATED_DEVICE_LOST = gettext_lazy('%(name)s: no connection')
DEVICE_FOUND = {
    DeviceKind.THERMOSTAT: gettext_lazy('%(name)s: the thermostat is back online'),
    DeviceKind.PLUG: gettext_lazy('%(name)s: the plug is back online'),
    DeviceKind.TEMPERATURE_SENSOR: gettext_lazy('%(name)s: the sensor is back online'),
}
ANY_DEVICE_FOUND = gettext_lazy('%(name)s: back online')
ZONE_OFF = gettext_lazy('%(name)s: the thermostat has been off since %(since)s although the schedule wants heat')
UNDATED_ZONE_OFF = gettext_lazy('%(name)s: the thermostat is off although the schedule wants heat')
ZONE_FOLLOWS_SCHEDULE = gettext_lazy('%(name)s: the thermostat follows the schedule again')
PHASE_OVERLOADED = gettext_lazy('Phase %(name)s is overloaded: %(amps)s A')
UNMEASURED_PHASE_OVERLOADED = gettext_lazy('Phase %(name)s is overloaded')
PHASE_BACK_TO_NORMAL = gettext_lazy('Phase %(name)s is back to normal')
TEPLO_RESUMED = gettext_lazy('teplo is running again. Outage %(began)s–%(ended)s (%(duration)s)')
MARK_CAUSE = gettext_lazy('Mark the cause in the panel: %(url)s')
ENERGY_YESTERDAY = gettext_lazy('Yesterday: %(kwh)s kWh (T1 %(t1)s · T2 %(t2)s), %(cost)s ₽.')
ENERGY_UNCORRECTED = gettext_lazy('Without the correction from the meter readings.')
ENERGY_SEEN = gettext_lazy('teplo saw %(percent)s%% of the minutes.')
ENERGY_SINCE = gettext_lazy('Since %(since)s: %(cost)s ₽.')
ENERGY_SINCE_AND_FORECAST = gettext_lazy('Since %(since)s: %(cost)s ₽, forecast for the month ≈ %(forecast)s ₽.')
ENERGY_MONTH_ENDED = gettext_lazy('The month ended on %(until)s: %(cost)s ₽, enter the new readings.')
MARK_CAUSE_WITHOUT_LINK = gettext_lazy('Mark the cause in the panel.')
DELIVERY_CHECK = gettext_lazy('teplo: test message. Alerts will arrive in this chat')


@dataclass(frozen=True, kw_only=True)
class AlertContent:
    kind: AlertKind
    transition: AlertTransition
    name: str
    device_kind: DeviceKind
    since: datetime | None
    amps: Decimal | None = None

    def text(self, at: datetime) -> str:
        return alert_text(
            kind=self.kind,
            transition=self.transition,
            name=self.name,
            device_kind=self.device_kind,
            since=self.since,
            at=at,
            amps=self.amps,
        )


@dataclass(frozen=True, kw_only=True)
class OutageContent:
    outage: Outage
    panel_url: str

    def text(self, at: datetime) -> str:
        return outage_text(self.outage, at, self.panel_url)


@dataclass(frozen=True, kw_only=True)
class EnergyReportContent:
    report: EnergyReport

    def text(self, at: datetime) -> str:  # noqa: ARG002
        return energy_report_text(self.report)


def energy_report_text(report: EnergyReport) -> str:
    amount = report.amount
    sentences = [
        str(ENERGY_YESTERDAY)
        % {
            'kwh': floatformat(amount.total_kwh, '1g'),
            't1': floatformat(amount.t1_kwh, '1g'),
            't2': floatformat(amount.t2_kwh, '1g'),
            'cost': floatformat(amount.cost, '0g'),
        },
    ]
    if not report.corrected:
        sentences.append(str(ENERGY_UNCORRECTED))
    if report.seen_percent is not None:
        sentences.append(str(ENERGY_SEEN) % {'percent': report.seen_percent})
    sentences.extend(_month_sentences(report))
    return ' '.join(sentences)


def alert_text(
    kind: AlertKind,
    transition: AlertTransition,
    name: str,
    device_kind: DeviceKind,
    since: datetime | None,
    at: datetime,
    amps: Decimal | None = None,
) -> str:
    if kind is AlertKind.PHASE_OVERLOAD:
        return _phase_text(transition, name, amps)

    template = _template(kind, transition, device_kind, dated=since is not None)
    return template % {'name': name, 'since': '' if since is None else _moment(since, at)}


def alert_text_from_payload(transition: AlertTransition, payload: Mapping[str, object], at: datetime) -> str | None:
    try:
        return alert_text(
            kind=AlertKind(str(payload['kind'])),
            transition=transition,
            name=str(payload['name']),
            device_kind=DeviceKind(str(payload['device_kind'])),
            since=_since(payload['since']),
            at=at,
            amps=_amps(payload.get('amps')),
        )
    except (KeyError, ValueError, InvalidOperation):
        return None


def outage_text(outage: Outage, at: datetime, panel_url: str) -> str:
    text = str(TEPLO_RESUMED) % interval_parts(outage.began_at, outage.ended_at, at)
    if not outage.power_cut:
        return text

    return f'{text}\n{_mark_cause(panel_url)}'


def interval_parts(began_at: datetime, ended_at: datetime, at: datetime) -> dict[str, str]:
    began = began_at.replace(second=0, microsecond=0)
    ended = ended_at.replace(second=0, microsecond=0)
    return {
        'began': _moment(began, at),
        'ended': _interval_end(ended, began, at),
        'duration': duration_text(ended - began),
    }


def delivery_check_text() -> str:
    return str(DELIVERY_CHECK)


def duration_text(duration: timedelta) -> str:
    hours, minutes = divmod(int(duration.total_seconds()) // 60, 60)
    if not hours:
        return gettext('%(minutes)s min') % {'minutes': minutes}

    if not minutes:
        return gettext('%(hours)s h') % {'hours': hours}

    return gettext('%(hours)s h %(minutes)s min') % {'hours': hours, 'minutes': minutes}


def _template(kind: AlertKind, transition: AlertTransition, device_kind: DeviceKind, *, dated: bool) -> str:
    if transition is AlertTransition.CLEARED:
        if kind is AlertKind.ZONE_OFF:
            return str(ZONE_FOLLOWS_SCHEDULE)

        return str(DEVICE_FOUND.get(device_kind, ANY_DEVICE_FOUND))

    if kind is AlertKind.ZONE_OFF:
        return str(ZONE_OFF if dated else UNDATED_ZONE_OFF)

    if dated:
        return str(DEVICE_LOST.get(device_kind, ANY_DEVICE_LOST))

    return str(UNDATED_DEVICE_LOST.get(device_kind, ANY_UNDATED_DEVICE_LOST))


def _month_sentences(report: EnergyReport) -> list[str]:
    if report.since is None or report.since_cost is None:
        return []

    since = date_format(timezone.localtime(report.since), 'd.m')
    cost = floatformat(report.since_cost, '0g')
    estimate = report.forecast
    if estimate is None:
        return [str(ENERGY_SINCE) % {'since': since, 'cost': cost}]

    if estimate.basis is ForecastBasis.PERIOD_ENDED:
        return [
            str(ENERGY_SINCE) % {'since': since, 'cost': cost},
            str(ENERGY_MONTH_ENDED)
            % {
                'until': date_format(timezone.localtime(estimate.period_end), 'd.m'),
                'cost': floatformat(estimate.amount.cost, '0g'),
            },
        ]

    return [
        str(ENERGY_SINCE_AND_FORECAST)
        % {'since': since, 'cost': cost, 'forecast': floatformat(estimate.amount.cost, '0g')},
    ]


def _phase_text(transition: AlertTransition, name: str, amps: Decimal | None) -> str:
    if transition is AlertTransition.CLEARED:
        return str(PHASE_BACK_TO_NORMAL) % {'name': name}

    if amps is None:
        return str(UNMEASURED_PHASE_OVERLOADED) % {'name': name}

    return str(PHASE_OVERLOADED) % {'name': name, 'amps': floatformat(amps, -1)}


def _mark_cause(panel_url: str) -> str:
    if not panel_url:
        return str(MARK_CAUSE_WITHOUT_LINK)

    return str(MARK_CAUSE) % {'url': panel_url}


def _since(value: object) -> datetime | None:
    if value is None:
        return None

    return datetime.fromisoformat(str(value))


def _amps(value: object) -> Decimal | None:
    if value is None:
        return None

    return Decimal(str(value))


def _moment(moment: datetime, reference: datetime) -> str:
    local = timezone.localtime(moment)
    if local.date() == timezone.localtime(reference).date():
        return date_format(local, 'H:i')

    return date_format(local, 'j E H:i')


def _interval_end(ended: datetime, began: datetime, at: datetime) -> str:
    local = timezone.localtime(ended)
    if local.date() == timezone.localtime(began).date():
        return date_format(local, 'H:i')

    return _moment(ended, at)
