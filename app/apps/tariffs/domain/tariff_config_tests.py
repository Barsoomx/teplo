from datetime import time

import pytest

from apps.core.domain.settings import SettingProblem
from apps.tariffs.domain.tariff import PeakInterval
from apps.tariffs.domain.tariff_config import peak_problems


@pytest.mark.parametrize(
    ('peaks', 'problems'),
    [
        ((PeakInterval(start=time(6), end=time(10)),), ()),
        ((PeakInterval(start=time(22), end=time(0)), PeakInterval(start=time(0), end=time(2))), ()),
        ((PeakInterval(start=time(0), end=time(0)),), ()),
        (
            (PeakInterval(start=time(6), end=time(10)), PeakInterval(start=time(10), end=time(6))),
            (SettingProblem(field='end', code='not_after_start', subject='1'),),
        ),
        (
            (PeakInterval(start=time(7), end=time(23)), PeakInterval(start=time(6), end=time(10))),
            (SettingProblem(field='start', code='overlap'),),
        ),
        ((PeakInterval(start=time(6), end=time(10)), PeakInterval(start=time(10), end=time(12))), ()),
    ],
    ids=[
        'one_interval',
        'across_midnight_in_two_rows',
        'the_whole_day',
        'end_before_start',
        'overlapping',
        'touching',
    ],
)
def test_peak_intervals_end_after_they_start_and_never_overlap(
    peaks: tuple[PeakInterval, ...],
    problems: tuple[SettingProblem, ...],
) -> None:
    assert peak_problems(peaks) == problems
