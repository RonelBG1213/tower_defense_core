"""The map: what it says about terrain, and what it refuses to be played as."""

from __future__ import annotations

import pytest

from tower_defense_core.core.level import Level, Wave, WaveSpec
from tower_defense_core.core.vec2 import Vec2

ROWS = (
    "#######",
    "#.T.T.#",
    "S,,,,,X",
    "#.T...#",
    "#######",
)

WAVES = (Wave(groups=(WaveSpec("grunt", count=4, spacing=40),), bounty=10),)


def make(rows=ROWS, waves=WAVES, **kwargs) -> Level:
    return Level(name="test", rows=rows, waves=waves, **kwargs)


def test_dimensions() -> None:
    level = make()
    assert (level.width, level.height) == (7, 5)
    assert level.pixel_size == (112, 80)


def test_reads_the_grid() -> None:
    level = make()
    assert level.is_path(2, 2)
    assert level.is_path(0, 2)  # the spawn counts as path
    assert level.is_path(6, 2)  # so does the goal
    assert not level.is_path(2, 1)
    assert level.is_plot(2, 1)
    assert not level.is_plot(1, 1)


def test_out_of_bounds_reads_as_rock() -> None:
    # So no caller needs a bounds check before asking about a tile.
    level = make()
    assert not level.is_path(-1, 0)
    assert not level.is_plot(99, 99)


def test_plots_come_back_in_reading_order() -> None:
    # Fixed rather than incidental: the balance bot builds down this list, so a
    # reshuffle would silently change what the balance numbers measure.
    assert make().plots() == ((2, 1), (4, 1), (2, 3))


def test_finds_the_spawn_and_goal() -> None:
    level = make()
    assert level.spawn_tile == (0, 2)
    assert level.goal_tile == (6, 2)


def test_tile_centre_is_the_middle_not_the_corner() -> None:
    assert make().tile_center(2, 1) == Vec2(40, 24)


def test_a_good_map_has_no_problems() -> None:
    assert make().problems() == []
    assert make().is_playable


def test_a_map_with_no_plots_is_refused() -> None:
    rows = ("#####", "S,,,X", "#####")
    assert any("nowhere to build" in p for p in make(rows=rows).problems())


def test_a_map_with_no_waves_is_refused() -> None:
    assert any("nothing to defend" in p for p in make(waves=()).problems())


def test_a_broken_route_surfaces_as_a_problem_not_an_exception() -> None:
    # problems() collects every complaint so a tool can print them all at once.
    rows = ("#####", "S,.,X", "#####")
    issues = make(rows=rows).problems()
    assert issues
    assert not make(rows=rows).is_playable


def test_ragged_rows_are_refused() -> None:
    rows = ("#####", "S,,,X", "###")
    assert any("same length" in p for p in make(rows=rows).problems())


def test_an_unknown_tile_character_is_refused() -> None:
    rows = ("##Q##", "S,,,X", "#####")
    assert any("unknown tile" in p for p in make(rows=rows).problems())


def test_a_wave_with_zero_spacing_is_refused() -> None:
    waves = (Wave(groups=(WaveSpec("grunt", count=4, spacing=0),)),)
    assert any("spacing of zero" in p for p in make(waves=waves).problems())


def test_a_wave_naming_an_unknown_creep_is_refused_when_the_bestiary_is_known() -> None:
    issues = make().problems(known_creeps=frozenset({"runner"}))
    assert any("not in creeps.json" in p for p in issues)
    # ...and geometry alone still passes, which is what lets make_level.py
    # validate what it wrote without loading the content files.
    assert make().problems() == []


def test_wave_counts_its_creeps() -> None:
    wave = Wave(groups=(WaveSpec("grunt", 4, 40), WaveSpec("brute", 2, 60, lead_in=90)))
    assert wave.creep_count == 6


def test_route_runs_from_spawn_to_goal() -> None:
    route = make().route()
    assert route.start == make().tile_center(0, 2)
    assert route.end == make().tile_center(6, 2)
    assert route.length == pytest.approx(96.0)
