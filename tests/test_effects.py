"""The rule the whole presentation layer is built to obey:

**turning effects off must not change the game.**

Damage numbers, sparks and screenshake exist because a silent hit feels like
nothing happened. None of them may feed back into the sim, and the way that is
guaranteed is structural -- effects are driven by an event stream the sim emits
and never reads, they tick on the renderer's clock, and they own their own rng.

The first test here is the one that matters. The rest guard the pieces of the
structure that make it true.
"""

from __future__ import annotations

import pygame

from tower_defense_core import config
from tower_defense_core.core.vec2 import Vec2
from tower_defense_core.game import autoplay, command
from tower_defense_core.game.events import Event, EventKind
from tower_defense_core.game.sim import step
from tower_defense_core.render.effects import Effects

from .helpers import CREEPS, TOWERS, make_world, run
from .test_sim import fingerprint


def play_with(effects_on: bool) -> list[tuple]:
    """Play a scripted map with effects on or off, logging the world each tick."""
    world = make_world(seed=11, gold=200)
    effects = Effects(enabled=effects_on, seed=11)
    bot = autoplay.Reference()

    log = []
    for _ in range(2500):
        step(world, bot.decide(world))
        # Exactly what PlayScene does each tick.
        effects.absorb(world.drain_events())
        effects.update()
        effects.shake_offset()
        log.append(fingerprint(world))
    return log


def test_the_same_map_plays_identically_with_effects_on_and_off() -> None:
    on = play_with(True)
    off = play_with(False)
    assert on == off
    # Guard against the comparison passing because nothing happened.
    assert len(set(on)) > 100


def test_effects_have_their_own_rng_not_the_worlds() -> None:
    """Sharing the world's rng is exactly how the rule above gets broken.

    Every spark drawn would advance the sim's random stream, so turning effects
    off would change every future roll.
    """
    world = make_world(seed=4)
    effects = Effects(enabled=True, seed=4)
    assert effects.rng is not world.rng

    before = world.rng.getstate()
    effects.absorb([Event(EventKind.KILL, Vec2(10, 10), source_id=1, amount=3)])
    for _ in range(20):
        effects.update()
        effects.shake_offset()
    assert world.rng.getstate() == before


def test_disabled_effects_spawn_nothing() -> None:
    effects = Effects(enabled=False)
    effects.absorb(
        [
            Event(EventKind.HIT, Vec2(0, 0), amount=5),
            Event(EventKind.KILL, Vec2(0, 0), amount=3),
            Event(EventKind.LEAK, Vec2(0, 0), amount=1),
        ]
    )
    effects.shake(20, strength=3)
    assert not effects.numbers
    assert not effects.sparks
    assert effects.shake_offset() == (0, 0)


def test_a_hit_makes_a_number_that_reports_what_landed() -> None:
    world = make_world()
    tower = world.place_tower((3, 1), TOWERS["beam"])
    tower.cooldown = 0
    brute = world.spawn_creep(CREEPS["brute"])
    brute.distance = 56.0
    step(world)

    effects = Effects(enabled=True)
    effects.absorb(world.events)
    # damage 20, pierce 10 vs armour 5 -- the number the player sees is what got
    # through, not what was rolled.
    assert [n.text for n in effects.numbers] == ["20"]


def test_numbers_and_sparks_expire() -> None:
    effects = Effects(enabled=True)
    effects.absorb([Event(EventKind.KILL, Vec2(0, 0), amount=5)])
    assert effects.numbers and effects.sparks

    for _ in range(200):
        effects.update()
    assert not effects.numbers
    assert not effects.sparks


def test_two_leaks_in_one_tick_do_not_add_their_shake() -> None:
    # Adding would throw the board off the screen.
    effects = Effects(enabled=True)
    effects.shake(10, strength=2)
    effects.shake(10, strength=3)
    assert effects.shake_strength == 3


def test_shake_decays_to_nothing() -> None:
    effects = Effects(enabled=True)
    effects.shake(5, strength=3)
    for _ in range(6):
        effects.update()
    assert effects.shake_offset() == (0, 0)


def test_shake_stays_within_its_strength() -> None:
    effects = Effects(enabled=True, seed=1)
    effects.shake(200, strength=2)
    for _ in range(100):
        dx, dy = effects.shake_offset()
        assert abs(dx) <= 2 and abs(dy) <= 2
        effects.update()


def test_clearing_drops_everything() -> None:
    # Called at a map boundary, so numbers from the map just cleared do not
    # drift over the one just started.
    effects = Effects(enabled=True)
    effects.absorb([Event(EventKind.KILL, Vec2(0, 0), amount=5)])
    effects.shake(20, strength=3)
    effects.clear()
    assert not effects.numbers and not effects.sparks
    assert effects.shake_offset() == (0, 0)


def test_every_event_kind_can_be_absorbed_without_raising() -> None:
    # A new EventKind with no case here should do nothing, not crash the frame.
    effects = Effects(enabled=True)
    effects.absorb([Event(kind, Vec2(4, 4), amount=2) for kind in EventKind])
