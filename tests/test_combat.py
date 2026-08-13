"""The damage pipeline, and the shots that deliver it."""

from __future__ import annotations

import pytest

from tower_defense_core.core.level import Wave, WaveSpec
from tower_defense_core.game import combat
from tower_defense_core.game.combat import effective_damage
from tower_defense_core.game.events import EventKind

from .helpers import CREEPS, TOWERS, make_level, make_world, run, run_until


# --- the pipeline ------------------------------------------------------------
def test_armour_is_flat_not_a_percentage() -> None:
    assert effective_damage(10, armour=0) == 10
    assert effective_damage(10, armour=4) == 6
    assert effective_damage(20, armour=4) == 16


def test_a_hit_always_gets_at_least_one_damage_through() -> None:
    """The most important number in the game.

    Without the floor, armour makes a creep flatly invulnerable to a whole tower
    and the game stops being about tower choice and starts being about whether
    you own the one tower that works.
    """
    assert effective_damage(4, armour=4) == 1
    assert effective_damage(1, armour=99) == 1


def test_pierce_cancels_armour_and_no_more() -> None:
    assert effective_damage(10, armour=6, pierce=6) == 10
    # Surplus pierce is wasted rather than becoming bonus damage -- otherwise
    # the tesla would scale with how *unarmoured* its target is, which is the
    # opposite of what it is for.
    assert effective_damage(10, armour=2, pierce=20) == 10


def test_a_shield_multiplies_what_armour_left() -> None:
    # Armour first, shield second. The other way round, the boss's shield would
    # be worth least against exactly the piercing shots it exists to blunt.
    assert effective_damage(20, armour=4, shielded=True, shield_reduction=0.5) == 8
    assert effective_damage(20, armour=4, pierce=4, shielded=True, shield_reduction=0.5) == 10


def test_a_shield_cannot_take_a_hit_below_one() -> None:
    assert effective_damage(2, armour=1, shielded=True, shield_reduction=0.01) == 1


# --- shots landing -----------------------------------------------------------
def build_and_arm(world, tile=(3, 1), tower="arrow"):
    """Place a tower directly, bypassing the economy, and clear its cooldown."""
    placed = world.place_tower(tile, TOWERS[tower])
    placed.cooldown = 0
    return placed


def test_a_hitscan_tower_damages_on_the_tick_it_fires() -> None:
    world = make_world()
    tower = build_and_arm(world, tile=(3, 1), tower="beam")
    creep = world.spawn_creep(CREEPS["grunt"])
    creep.distance = 56.0  # under the tower

    run(world, 1)
    assert creep.hp < CREEPS["grunt"].hp
    assert tower.cooldown > 0


def test_a_projectile_takes_time_to_arrive() -> None:
    world = make_world()
    build_and_arm(world, tile=(3, 1), tower="arrow")
    creep = world.spawn_creep(CREEPS["grunt"])
    creep.distance = 56.0

    run(world, 1)
    assert creep.hp == CREEPS["grunt"].hp, "a bolt should still be in flight"
    assert world.projectiles

    run_until(world, lambda w: creep.hp < CREEPS["grunt"].hp)


def test_splash_catches_neighbours_at_full_damage() -> None:
    # No falloff: full damage inside the radius, none outside. Falloff would
    # make a cannon impossible to place deliberately.
    world = make_world()
    build_and_arm(world, tile=(6, 1), tower="splash")
    close = world.spawn_creep(CREEPS["grunt"])
    close.distance = 104.0
    also_close = world.spawn_creep(CREEPS["grunt"])
    also_close.distance = 112.0
    far = world.spawn_creep(CREEPS["grunt"])
    far.distance = 8.0

    run_until(world, lambda w: close.hp < CREEPS["grunt"].hp)
    assert also_close.hp < CREEPS["grunt"].hp
    assert far.hp == CREEPS["grunt"].hp


def test_a_kill_pays_its_bounty_on_the_tick_it_dies() -> None:
    world = make_world()
    build_and_arm(world, tile=(3, 1), tower="beam")
    creep = world.spawn_creep(CREEPS["grunt"])
    creep.distance = 56.0
    creep.hp = 5
    before = world.gold

    run(world, 1)
    assert world.gold == before + CREEPS["grunt"].bounty
    assert any(e.kind is EventKind.KILL for e in world.events)


def test_a_frost_hit_slows_and_a_warded_creep_shrugs_it_off() -> None:
    world = make_world()
    build_and_arm(world, tile=(3, 1), tower="frost")
    grunt = world.spawn_creep(CREEPS["grunt"])
    grunt.distance = 56.0
    warded = world.spawn_creep(CREEPS["warded"])
    warded.distance = 56.0

    run_until(world, lambda w: grunt.is_slowed or warded.is_slowed, limit=600)
    run(world, 200)
    assert not warded.is_slowed


def test_arrows_cannot_kill_a_brute_but_a_beam_can() -> None:
    """Armour changing *which* tower you want, demonstrated end to end.

    Arrow damage 5 into armour 5 is the 1-damage floor; beam damage 20 with
    pierce 10 ignores the armour entirely.
    """
    def brute_hp_after(tower_id: str, ticks: int) -> int:
        world = make_world()
        build_and_arm(world, tile=(3, 1), tower=tower_id)
        build_and_arm(world, tile=(6, 1), tower=tower_id)
        brute = world.spawn_creep(CREEPS["brute"])
        run(world, ticks)
        return brute.hp

    assert brute_hp_after("arrow", 600) > 50
    assert brute_hp_after("beam", 600) <= 0


def test_a_shell_whose_target_dies_mid_flight_still_detonates() -> None:
    # The difference between a cannon that feels like artillery and one that
    # feels like it cheats.
    world = make_world()
    build_and_arm(world, tile=(6, 1), tower="splash")
    doomed = world.spawn_creep(CREEPS["grunt"])
    doomed.distance = 104.0
    neighbour = world.spawn_creep(CREEPS["grunt"])
    neighbour.distance = 110.0

    run(world, 1)
    assert world.projectiles, "the shell should be in flight"
    doomed.hp = 0  # something else finishes it

    run_until(world, lambda w: neighbour.hp < CREEPS["grunt"].hp, limit=200)


def test_a_shot_expires_rather_than_flying_forever() -> None:
    world = make_world()
    tower = build_and_arm(world, tile=(3, 1), tower="arrow")
    creep = world.spawn_creep(CREEPS["grunt"])
    creep.distance = 56.0
    run(world, 1)
    shot = world.projectiles[0]
    shot.ticks_left = 1
    shot.speed = 0.0
    shot.aim = shot.pos + (shot.pos - tower.pos) + (100.0, 100.0)

    run(world, 2)
    assert not world.projectiles


def test_towers_fire_in_id_order() -> None:
    """Not cosmetic. Two towers resolving in a different order kill different
    creeps -- the first may finish something the second would have wasted a shot
    on -- so the order has to be a decision, not whatever the list held."""
    world = make_world()
    first = build_and_arm(world, tile=(3, 1), tower="beam")
    second = build_and_arm(world, tile=(6, 1), tower="beam")
    assert first.id < second.id

    world.spawn_creep(CREEPS["grunt"]).distance = 88.0
    run(world, 1)

    shots = [e for e in world.events if e.kind is EventKind.SHOOT]
    assert [e.source_id for e in shots] == sorted(e.source_id for e in shots)


def test_the_hit_event_reports_what_landed_not_what_was_rolled() -> None:
    # A damage number showing the raw value would tell a player their arrows
    # are working on a brute when they are not.
    world = make_world()
    build_and_arm(world, tile=(3, 1), tower="beam")
    brute = world.spawn_creep(CREEPS["brute"])
    brute.distance = 56.0

    run(world, 1)
    hit = next(e for e in world.events if e.kind is EventKind.HIT)
    assert hit.amount == 20  # pierce 10 vs armour 5 -> full damage
    assert brute.hp == CREEPS["brute"].hp - 20
