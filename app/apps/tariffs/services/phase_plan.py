from decimal import Decimal
from typing import Protocol

from apps.power.domain.loads import MEASURED_PHASES, LoadKind
from apps.power.domain.ports import LoadSettingsStore, LoadStore
from apps.power.repositories.load import LoadRepository
from apps.power.repositories.load_settings import LoadSettingsRepository
from apps.tariffs.domain.energy import PhasePlan


class VoltageStore(Protocol):
    def nominal_voltage(self) -> Decimal: ...


class PhasePlanReader:
    def __init__(self, load_settings: LoadSettingsStore, voltage: VoltageStore, loads: LoadStore) -> None:
        self._load_settings = load_settings
        self._voltage = voltage
        self._loads = loads

    @classmethod
    def init(cls) -> 'PhasePlanReader':
        return cls(load_settings=LoadSettingsRepository(), voltage=LoadSettingsRepository(), loads=LoadRepository())

    def plan(self) -> PhasePlan:
        control = self._load_settings.control()
        estimated = control.estimate.phase
        on_estimated = (
            []
            if estimated is None
            else [record for record in self._loads.all_records() if record.effective_phase is estimated]
        )
        return PhasePlan(
            clamped=tuple(phase.value for phase in MEASURED_PHASES if phase is not estimated),
            estimated=None if estimated is None else estimated.value,
            base_amps=control.estimate.base_amps,
            plugs=tuple(sorted(record.device_slug for record in on_estimated if record.kind is LoadKind.PLUG)),
            units=tuple(
                sorted(
                    (record.device_slug, record.rated_amps or record.effective_amps(control.default_amps))
                    for record in on_estimated
                    if record.kind is LoadKind.SOURCE
                ),
            ),
            floors=tuple(
                sorted(
                    (record.device_slug, record.effective_amps(control.default_amps))
                    for record in on_estimated
                    if record.kind is LoadKind.ZONE
                ),
            ),
            voltage=self._voltage.nominal_voltage(),
            estimated_until=None if estimated is None else control.estimate.until,
        )
