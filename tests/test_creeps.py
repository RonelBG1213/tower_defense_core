"""Creep content and live state -- including the rules the ice and poison
towers rest on."""

from __future__ import annotations

import pytest

from tower_defense_core import config
from tower_defense_core.game.creeps import CreepType, load_creeps, spawn


def make_type(**kwargs) -> CreepType:
    base = {"id": "t", "name": "T", "sprite": "grunt", "hp": 30, "speed": 0.5}
    return CreepType(**{**base, **kwargs})


def test_loads_the_shipped_content() -> None:
    creeps = load_creeps(config.CREEPS_DATA)
    assert {"runner", "grunt", "swarm", "brute", "warded", "warlord"} <= set(creeps)


def test_underscore_keys_are_comments_not_creeps() -> None:
    creeps = load_creeps(config.CREEPS_DATA)
    assert not any(key.startswith("_") for key in creeps)


def test_every_shipped_creep_has_a_sprite_the_atlas_knows() -> None:
    for creep in load_creeps(config.CREEPS_DATA).values():
        assert creep.sprite in config.SPRITE_ORDER, creep.id


def test_a_fresh_creep_starts_at_the_beginning_at_full_health() -> None:
    creep = spawn(1, make_type(hp=30))
    assert creep.distance == 0.0
    assert creep.hp == 30
    assert creep.is_alive


def test_speed_now_is_the_base_speed_when_unslowed() -> None:
    creep = spawn(1, make_type(speed=0.7))
    assert creep.speed_now == pytest.approx(0.7)


def test_a_slow_reduces_speed_for_a_limited_time() -> None:
    creep = spawn(1, make_type(speed=0.8))
    creep.apply_slow(0.5, ticks=30)
    assert creep.is_slowed
    assert creep.speed_now == pytest.approx(0.4)

    creep.slow_ticks = 0
    assert creep.speed_now == pytest.approx(0.8)


def test_the_strongest_slow_wins_rather_than_the_two_multiplying() -> None:
    # Stacking multiplicatively would let four cheap ice towers pin a wave in
    # place forever, which is an off switch rather than a defense.
    creep = spawn(1, make_type(speed=1.0))
    creep.apply_slow(0.5, ticks=30)
    creep.apply_slow(0.5, ticks=30)
    assert creep.speed_now == pytest.approx(0.5)

    creep.apply_slow(0.3, ticks=30)
    assert creep.speed_now == pytest.approx(0.3)


def test_a_weaker_slow_still_refreshes_the_duration() -> None:
    # A second ice tower buys coverage and time, never a deeper freeze.
    creep = spawn(1, make_type(speed=1.0))
    creep.apply_slow(0.3, ticks=20)
    creep.apply_slow(0.6, ticks=90)
    assert creep.speed_now == pytest.approx(0.3)
    assert creep.slow_ticks == 90


def test_a_slow_immune_creep_ignores_the_ice_entirely() -> None:
    creep = spawn(1, make_type(speed=1.0, slow_immune=True))
    creep.apply_slow(0.2, ticks=200)
    assert not creep.is_slowed
    assert creep.speed_now == pytest.approx(1.0)


def test_the_boss_starts_on_shield_cooldown_not_shielded() -> None:
    # So the fight opens with a window you can hurt it in.
    warlord = load_creeps(config.CREEPS_DATA)["warlord"]
    boss = spawn(1, warlord)
    assert not boss.is_shielded
    assert boss.shield_cooldown == warlord.shield_period
    assert warlord.shields


def test_only_the_boss_shields() -> None:
    for creep in load_creeps(config.CREEPS_DATA).values():
        if creep.id != "warlord":
            assert not creep.shields, creep.id


def test_health_fraction_is_clamped() -> None:
    creep = spawn(1, make_type(hp=40))
    assert creep.health_fraction == pytest.approx(1.0)
    creep.hp = -10
    assert creep.health_fraction == pytest.approx(0.0)
    assert not creep.is_alive


# --- poison ------------------------------------------------------------------
# The same refresh rule as the slow, for the same reason: doses that added up
# would make four cheap poison towers a delete button rather than a defense.
def test_a_stronger_dose_replaces_a_weaker_one() -> None:
    creep = spawn(1, make_type())
    creep.apply_poison(4, ticks=100, interval=30)
    creep.apply_poison(9, ticks=60, interval=20)
    assert creep.poison_damage == 9
    assert creep.poison_ticks == 100, "the longer duration survives"


def test_a_weaker_dose_only_refreshes_the_duration() -> None:
    creep = spawn(1, make_type())
    creep.apply_poison(9, ticks=60, interval=20)
    creep.apply_poison(4, ticks=200, interval=30)
    assert creep.poison_damage == 9
    assert creep.poison_ticks == 200


def test_poison_waits_out_an_interval_before_it_first_bites() -> None:
    # Otherwise a "damage over time" tower is a burst tower with a tail on it.
    creep = spawn(1, make_type())
    creep.apply_poison(5, ticks=120, interval=30)
    assert creep.poison_next == 30


def test_a_warded_creep_is_immune_to_the_ice_but_not_to_poison() -> None:
    """The warded creep is the counter to the ice tower specifically. Making it
    shrug off poison as well would leave it with no answer at all."""
    creep = spawn(1, make_type(slow_immune=True))
    creep.apply_slow(0.5, 60)
    creep.apply_poison(5, ticks=120, interval=30)
    assert not creep.is_slowed
    assert creep.is_poisoned


def test_clearing_poison_leaves_nothing_behind() -> None:
    creep = spawn(1, make_type())
    creep.apply_poison(5, ticks=120, interval=30, source=4)
    creep.clear_poison()
    assert not creep.is_poisoned
    assert creep.poison_damage == 0 and creep.poison_source is None
