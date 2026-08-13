"""The wave scheduler: a recipe turned into arrivals over time."""

from __future__ import annotations

import pytest

from tower_defense_core.core.level import Wave, WaveSpec
from tower_defense_core.game.waves import Schedule


def drain(schedule: Schedule, ticks: int) -> list[tuple[int, str]]:
    """Every spawn over `ticks`, paired with the tick it happened on."""
    out = []
    for tick in range(ticks):
        for creep_id in schedule.advance():
            out.append((tick, creep_id))
    return out


def test_a_group_spawns_evenly_spaced() -> None:
    schedule = Schedule.for_wave(Wave(groups=(WaveSpec("grunt", count=3, spacing=10),)))
    assert drain(schedule, 40) == [(0, "grunt"), (10, "grunt"), (20, "grunt")]


def test_lead_in_puts_the_next_group_behind_the_last() -> None:
    # This is how you send brutes *behind* grunts rather than among them.
    wave = Wave(
        groups=(
            WaveSpec("grunt", count=2, spacing=10),
            WaveSpec("brute", count=2, spacing=5, lead_in=30),
        )
    )
    assert drain(Schedule.for_wave(wave), 100) == [
        (0, "grunt"),
        (10, "grunt"),
        # cursor sat at 20 after the grunts; +30 lead-in.
        (50, "brute"),
        (55, "brute"),
    ]


def test_the_whole_timetable_is_computed_up_front() -> None:
    # A wave is then a pure function of its data: the same wave takes the same
    # number of ticks every time, so a balance number measured once stays true.
    wave = Wave(groups=(WaveSpec("grunt", count=4, spacing=12),))
    schedule = Schedule.for_wave(wave)
    assert schedule.total_spawns == 4
    assert schedule.last_spawn_tick == 36
    assert schedule.timetable == ((0, "grunt"), (12, "grunt"), (24, "grunt"), (36, "grunt"))


def test_two_groups_landing_on_the_same_tick_both_spawn() -> None:
    # Silently dropping the second would make a wave quietly smaller than its
    # data says.
    wave = Wave(
        groups=(WaveSpec("grunt", count=1, spacing=10), WaveSpec("runner", count=1, spacing=10))
    )
    schedule = Schedule.for_wave(wave)
    assert sorted(schedule.advance()) == ["grunt"]
    # The second group's lead_in is 0, so its first creep is 10 ticks after the
    # first group's cursor moved on.
    assert schedule.timetable[1] == (10, "runner")


def test_all_released_flips_only_once_the_last_creep_is_out() -> None:
    schedule = Schedule.for_wave(Wave(groups=(WaveSpec("grunt", count=2, spacing=10),)))
    assert not schedule.all_released
    drain(schedule, 10)
    assert not schedule.all_released
    drain(schedule, 1)
    assert schedule.all_released


def test_all_released_is_not_the_same_as_the_wave_being_over() -> None:
    # Whether the board is empty is a question about the world, not the schedule.
    schedule = Schedule.for_wave(Wave(groups=(WaveSpec("grunt", count=1, spacing=10),)))
    drain(schedule, 1)
    assert schedule.all_released


def test_progress_runs_from_zero_to_one() -> None:
    schedule = Schedule.for_wave(Wave(groups=(WaveSpec("grunt", count=3, spacing=10),)))
    assert schedule.progress() == pytest.approx(0.0)
    drain(schedule, 10)
    assert schedule.progress() == pytest.approx(0.5)
    drain(schedule, 50)
    assert schedule.progress() == pytest.approx(1.0)


def test_a_single_creep_wave_is_immediately_at_full_progress() -> None:
    schedule = Schedule.for_wave(Wave(groups=(WaveSpec("boss", count=1, spacing=10),)))
    assert schedule.progress() == pytest.approx(1.0)


def test_an_empty_wave_releases_nothing_and_does_not_divide_by_zero() -> None:
    schedule = Schedule.for_wave(Wave(groups=()))
    assert drain(schedule, 20) == []
    assert schedule.all_released
    assert schedule.progress() == pytest.approx(1.0)
