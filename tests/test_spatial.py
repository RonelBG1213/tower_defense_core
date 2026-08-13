"""The broadphase. Candidates, never answers."""

from __future__ import annotations

from tower_defense_core.core.spatial import SpatialHash
from tower_defense_core.core.vec2 import Vec2


def test_query_finds_things_in_range() -> None:
    grid: SpatialHash = SpatialHash(cell=32)
    grid.insert(Vec2(10, 10), "near")
    grid.insert(Vec2(500, 500), "far")

    found = set(grid.query(Vec2(12, 12), 20))
    assert "near" in found
    assert "far" not in found


def test_query_returns_candidates_not_hits() -> None:
    # Something in a touched bucket but outside the radius still comes back --
    # that is the contract, and callers run the exact test themselves.
    grid: SpatialHash = SpatialHash(cell=64)
    grid.insert(Vec2(60, 60), "corner")

    assert "corner" in set(grid.query(Vec2(5, 5), 10))


def test_rebuild_drops_the_previous_contents() -> None:
    grid: SpatialHash = SpatialHash(cell=32)
    grid.insert(Vec2(0, 0), "stale")

    grid.rebuild([Vec2(0, 0)], lambda item: item)

    assert "stale" not in set(grid.query(Vec2(0, 0), 100))
    assert len(grid) == 1


def test_query_order_is_stable_for_the_same_positions() -> None:
    # Not meaningful order -- just repeatable, which is what a seeded sim needs.
    positions = [Vec2(x * 7.0, x * 3.0) for x in range(20)]
    grid: SpatialHash = SpatialHash(cell=32)
    grid.rebuild(positions, lambda item: item)

    first = list(grid.query(Vec2(50, 20), 80))
    second = list(grid.query(Vec2(50, 20), 80))
    assert first == second
