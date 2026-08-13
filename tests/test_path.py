"""The route tracer -- the piece the plan flagged as most likely to be wrong.

Two halves. Tracing turns a picture into an ordered corridor and must refuse
anything ambiguous rather than guess. `Route` then measures that corridor in
pixels, and every creep in the game is one float into it.
"""

from __future__ import annotations

import math

import pytest

from tower_defense_core.core.path import Route, RouteError, trace_route, trace_tiles
from tower_defense_core.core.vec2 import Vec2

STRAIGHT = (
    "#####",
    "S,,,X",
    "#####",
)

CORNER = (
    "#####",
    "S,,,#",
    "###,#",
    "###X#",
)


# --- tracing -----------------------------------------------------------------
def test_straight_corridor_traces_in_order() -> None:
    assert trace_tiles(STRAIGHT) == ((0, 1), (1, 1), (2, 1), (3, 1), (4, 1))


def test_corner_follows_the_turn() -> None:
    assert trace_tiles(CORNER) == ((0, 1), (1, 1), (2, 1), (3, 1), (3, 2), (3, 3))


def test_a_branch_is_refused_and_blames_the_fork() -> None:
    # (2, 1) has three path neighbours. There is no correct answer, so guessing
    # one would make the map play differently from how it reads.
    branched = (
        "##,##",
        "S,,,X",
        "#####",
    )
    with pytest.raises(RouteError, match=r"\(2, 1\) touches 3 path tiles"):
        trace_tiles(branched)


def test_a_dead_end_stub_is_blamed_on_the_fork_not_the_stub() -> None:
    # The same map produces two complaints at once -- a degree-3 fork and a
    # degree-1 stub end. The fork is the mistake; sending the author to (2, 0)
    # would send them to the wrong end of the problem.
    branched = (
        "##,##",
        "S,,,X",
        "#####",
    )
    with pytest.raises(RouteError) as caught:
        trace_tiles(branched)
    assert "(2, 0)" not in str(caught.value)


def test_a_gap_in_the_path_is_refused() -> None:
    gapped = (
        "#####",
        "S,.,X",
        "#####",
    )
    with pytest.raises(RouteError):
        trace_tiles(gapped)


def test_two_spawns_are_refused() -> None:
    with pytest.raises(RouteError, match="exactly one 'S'"):
        trace_tiles(("S,,,X", "S####"))


def test_a_missing_goal_is_refused() -> None:
    with pytest.raises(RouteError, match="exactly one 'X'"):
        trace_tiles(("#####", "S,,,,", "#####"))


def test_path_tiles_stranded_off_the_route_are_refused() -> None:
    # A second corridor that goes nowhere. It would silently never be walked.
    stranded = (
        "#####",
        "S,,,X",
        "#,,##",
        "#####",
    )
    with pytest.raises(RouteError):
        trace_tiles(stranded)


def test_diagonals_are_not_path_steps() -> None:
    # These two tiles touch only at a corner, so this is a gap, not a route.
    with pytest.raises(RouteError):
        trace_tiles(("S####", "#,,,#", "###,X"))


# --- measuring ---------------------------------------------------------------
def test_route_length_is_the_sum_of_its_segments() -> None:
    route = trace_route(STRAIGHT, tile=16)
    # Five tiles, four 16px gaps between their centres.
    assert route.length == pytest.approx(64.0)


def test_point_at_starts_on_the_spawn_and_ends_on_the_goal() -> None:
    route = trace_route(STRAIGHT, tile=16)
    assert route.point_at(0.0) == pytest.approx(Vec2(8, 24))
    assert route.point_at(route.length) == pytest.approx(Vec2(72, 24))


def test_point_at_clamps_at_both_ends_rather_than_raising() -> None:
    # A creep past the end has leaked and is about to be removed; asking it to
    # draw itself one last time must not be an error.
    route = trace_route(STRAIGHT, tile=16)
    assert route.point_at(-50.0) == route.start
    assert route.point_at(route.length + 500.0) == route.end


def test_point_at_interpolates_within_a_segment() -> None:
    route = trace_route(STRAIGHT, tile=16)
    assert route.point_at(8.0) == pytest.approx(Vec2(16, 24))
    assert route.point_at(24.0) == pytest.approx(Vec2(32, 24))


def test_point_at_crosses_a_corner_correctly() -> None:
    route = trace_route(CORNER, tile=16)
    # Three segments across the top (48px), then the turn heads downward.
    assert route.point_at(48.0) == pytest.approx(Vec2(56, 24))
    assert route.point_at(56.0) == pytest.approx(Vec2(56, 32))


def test_direction_at_reports_the_heading() -> None:
    route = trace_route(CORNER, tile=16)
    assert route.direction_at(10.0) == pytest.approx(Vec2(1, 0))
    assert route.direction_at(60.0) == pytest.approx(Vec2(0, 1))


def test_fraction_at_spans_zero_to_one() -> None:
    route = trace_route(STRAIGHT, tile=16)
    assert route.fraction_at(0.0) == pytest.approx(0.0)
    assert route.fraction_at(route.length / 2) == pytest.approx(0.5)
    assert route.fraction_at(route.length * 2) == pytest.approx(1.0)


def test_a_route_needs_two_waypoints() -> None:
    with pytest.raises(RouteError):
        Route.from_waypoints((Vec2(0, 0),))


def test_equal_spacing_in_time_stays_equal_spacing_on_the_path() -> None:
    """The property the wave schedule rests on.

    Two creeps of one type released N ticks apart must stay N ticks apart for
    the whole route, corners included -- otherwise a spacing number in the wave
    data means something different on every map.
    """
    route = trace_route(CORNER, tile=16)
    speed = 0.7
    lead, trail = 0.0, 0.0
    for tick in range(100):
        lead = min(lead + speed, route.length)
        if tick >= 30:
            trail = min(trail + speed, route.length)
    # Neither has reached the end, so the gap is untouched by clamping.
    assert lead < route.length
    assert lead - trail == pytest.approx(30 * speed)
    assert route.point_at(lead).distance_to(route.point_at(trail)) <= 30 * speed + 1e-9


def test_a_long_route_does_not_drift() -> None:
    # point_at is a lookup, not an accumulation, so there is no float creep to
    # accumulate. Pinned because switching to per-tick stepping would break it.
    rows = ("S" + "," * 200 + "X",)
    route = trace_route(rows, tile=16)
    assert route.point_at(route.length).x == pytest.approx(201 * 16 + 8)
    assert route.length == pytest.approx(201 * 16)
    assert not math.isnan(route.point_at(route.length / 3).x)
