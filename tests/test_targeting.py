"""Target policies. Four of them, and the whole point is that they disagree."""

from __future__ import annotations

import pytest

from tower_defense_core.core.vec2 import Vec2
from tower_defense_core.game.creeps import Creep
from tower_defense_core.game.targeting import (
    POLICY_ORDER,
    UnknownPolicy,
    acquire,
    next_policy,
)
from tower_defense_core.game.towers import build

from .helpers import CREEPS, TOWERS


def creep(creep_id: int, distance: float, x: float, hp: int = 30, kind: str = "grunt") -> Creep:
    made = Creep(id=creep_id, type=CREEPS[kind], hp=hp, distance=distance)
    made.world_pos = Vec2(x, 40.0)
    return made


def tower_at(x: float, policy: str, kind: str = "arrow"):
    made = build(1, TOWERS[kind], (0, 0), Vec2(x, 40.0))
    made.policy = policy
    return made


# A tower at x=100 with range 60 reaches 40..160.
LINE_UP = [
    creep(1, distance=10.0, x=20.0, hp=30),   # out of range
    creep(2, distance=40.0, x=80.0, hp=10),   # in range, furthest from goal
    creep(3, distance=70.0, x=110.0, hp=90),  # in range, closest to the tower
    creep(4, distance=95.0, x=140.0, hp=25),  # in range, nearest the goal
]


def test_first_takes_the_creep_nearest_the_goal() -> None:
    assert acquire(tower_at(100, "first"), LINE_UP).id == 4


def test_last_takes_the_creep_furthest_from_the_goal() -> None:
    # ...among those in range. The one at x=50 is out of range and never counts.
    assert acquire(tower_at(100, "last"), LINE_UP).id == 2


def test_closest_takes_the_creep_nearest_the_tower() -> None:
    assert acquire(tower_at(100, "closest"), LINE_UP).id == 3


def test_strongest_takes_the_creep_with_the_most_health_left() -> None:
    assert acquire(tower_at(100, "strongest"), LINE_UP).id == 3


def test_out_of_range_creeps_are_never_picked() -> None:
    only_far = [creep(9, distance=0.0, x=400.0)]
    assert acquire(tower_at(100, "first"), only_far) is None


def test_dead_creeps_are_never_picked() -> None:
    # The broadphase can hand over a creep killed earlier this tick by another
    # tower; filtering is this function's job, not the caller's.
    corpse = creep(9, distance=50.0, x=100.0, hp=0)
    assert acquire(tower_at(100, "first"), [corpse]) is None


def test_nothing_in_range_returns_none() -> None:
    assert acquire(tower_at(100, "first"), []) is None


def test_ties_break_on_creep_id_not_list_order() -> None:
    """The property a seeded map depends on.

    Two creeps released on the same tick sit at the same `distance` forever, so
    `first` is genuinely tied for the whole wave. Resolving that by list order
    would reshuffle whenever the creep list was rebuilt.
    """
    twins = [creep(7, distance=50.0, x=100.0), creep(3, distance=50.0, x=100.0)]
    assert acquire(tower_at(100, "first"), twins).id == 3
    assert acquire(tower_at(100, "first"), list(reversed(twins))).id == 3


def test_strongest_breaks_a_health_tie_toward_the_goal() -> None:
    # Two identical creeps: shoot the one that is about to get through.
    twins = [creep(1, distance=20.0, x=90.0, hp=30), creep(2, distance=80.0, x=130.0, hp=30)]
    assert acquire(tower_at(100, "strongest"), twins).id == 2


def test_a_tower_falls_back_to_its_types_policy() -> None:
    plain = build(1, TOWERS["arrow"], (0, 0), Vec2(100.0, 40.0))
    assert plain.target_policy == "first"
    assert acquire(plain, LINE_UP).id == 4


def test_an_unknown_policy_is_refused_by_name() -> None:
    with pytest.raises(UnknownPolicy, match="nearest-the-pub"):
        acquire(tower_at(100, "nearest-the-pub"), LINE_UP)


def test_the_policy_cycle_returns_to_where_it_started() -> None:
    name = POLICY_ORDER[0]
    for _ in POLICY_ORDER:
        name = next_policy(name)
    assert name == POLICY_ORDER[0]


def test_cycling_from_an_unknown_policy_lands_somewhere_valid() -> None:
    assert next_policy("nonsense") == POLICY_ORDER[0]


# --- spread ------------------------------------------------------------------
def test_acquire_many_returns_distinct_creeps_in_policy_order() -> None:
    """Spread's bullets go to the creeps the tower would have shot next anyway,
    which is what makes a spread tower readable rather than scattershot."""
    from tower_defense_core.game.targeting import acquire_many

    tower = tower_at(40.0, "first")
    creeps = [creep(1, 10.0, 40.0), creep(2, 30.0, 44.0), creep(3, 20.0, 48.0)]

    picked = acquire_many(tower, creeps, 2)
    assert [c.id for c in picked] == [2, 3]
    assert len({c.id for c in picked}) == 2


def test_acquire_many_returns_what_it_can_when_asked_for_more() -> None:
    # The caller doubles the spare bullets up on the best target rather than
    # dropping them -- see combat.fire_towers.
    from tower_defense_core.game.targeting import acquire_many

    tower = tower_at(40.0, "first")
    assert len(acquire_many(tower, [creep(1, 10.0, 40.0)], 3)) == 1
    assert acquire_many(tower, [], 3) == []


def test_acquire_is_acquire_many_of_one() -> None:
    tower = tower_at(40.0, "first")
    creeps = [creep(1, 10.0, 40.0), creep(2, 30.0, 44.0)]
    from tower_defense_core.game.targeting import acquire_many

    assert acquire(tower, creeps) is acquire_many(tower, creeps, 1)[0]
