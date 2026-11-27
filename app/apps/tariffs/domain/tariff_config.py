from collections.abc import Sequence
from datetime import time
from itertools import pairwise

from apps.core.domain.settings import SettingProblem
from apps.tariffs.domain.tariff import MIDNIGHT, PeakInterval

DAY_MINUTES = 24 * 60


def peak_problems(peaks: Sequence[PeakInterval]) -> tuple[SettingProblem, ...]:
    problems = [
        SettingProblem(field='end', code='not_after_start', subject=str(index))
        for index, peak in enumerate(peaks)
        if not ends_after_start(peak)
    ]
    if problems:
        return tuple(problems)

    spans = sorted(_minutes(peak) for peak in peaks)
    if any(later[0] < earlier[1] for earlier, later in pairwise(spans)):
        return (SettingProblem(field='start', code='overlap'),)

    return ()


def ends_after_start(peak: PeakInterval) -> bool:
    return peak.end == MIDNIGHT or peak.end > peak.start


def _minutes(peak: PeakInterval) -> tuple[int, int]:
    end = DAY_MINUTES if peak.end == MIDNIGHT else _of(peak.end)
    return _of(peak.start), end


def _of(at: time) -> int:
    return at.hour * 60 + at.minute
