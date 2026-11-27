from decimal import Decimal, InvalidOperation

from apps.power.domain.ev_detection import OpenEvCharge
from apps.power.domain.loads import MEASURED_PHASES
from apps.telemetry.models import JournalEntry

EV_CHARGING_STARTED = 'ev_charging_started'
EV_CHARGING_STOPPED = 'ev_charging_stopped'
LATEST_ENTRIES = 50


class EvChargeRepository:
    @staticmethod
    def open_charges() -> tuple[OpenEvCharge, ...]:
        latest: dict[str, JournalEntry] = {}
        entries = JournalEntry.objects.filter(kind__in=(EV_CHARGING_STARTED, EV_CHARGING_STOPPED)).order_by('-id')
        for entry in entries[:LATEST_ENTRIES]:
            latest.setdefault(entry.subject, entry)
        charges = (_charge(entry) for entry in latest.values() if entry.kind == EV_CHARGING_STARTED)
        return tuple(sorted((charge for charge in charges if charge is not None), key=lambda charge: charge.phase))


def _charge(entry: JournalEntry) -> OpenEvCharge | None:
    phase = next((phase for phase in MEASURED_PHASES if phase == entry.subject), None)
    payload = entry.payload if isinstance(entry.payload, dict) else {}
    try:
        amps = Decimal(str(payload['amps']))
        before = Decimal(str(payload['before']))
    except (KeyError, InvalidOperation):
        return None

    return None if phase is None else OpenEvCharge(phase=phase, amps=amps, before=before)
