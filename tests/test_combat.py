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
    # the laser would scale with how *unarmoured* its target is, which is the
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


def test_an_ice_hit_slows_and_a_warded_creep_shrugs_it_off() -> None:
    world = make_world()
    build_and_arm(world, tile=(3, 1), tower="ice")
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


# --- poison ------------------------------------------------------------------
# The wound rather than the impact. Everything here is about the one thing that
# makes the tower worth its price: armour does not apply to it.
def test_poison_keeps_killing_after_the_shot_that_delivered_it() -> None:
    world = make_world()
    tower = build_and_arm(world, tile=(3, 1), tower="venom")
    grunt = world.spawn_creep(CREEPS["grunt"])
    grunt.distance = 56.0

    run(world, 1)
    hp_after_impact = grunt.hp
    assert grunt.is_poisoned

    # The tower is gone; only the wound is still working.
    world.remove_tower(tower)
    run(world, 60)
    assert grunt.hp < hp_after_impact


def test_poison_ignores_armour_entirely() -> None:
    """Its whole reason to exist. A 5-damage dose into armour 5 would be the
    1-damage floor if it went through the armour step."""
    world = make_world()
    tower = build_and_arm(world, tile=(3, 1), tower="venom")
    brute = world.spawn_creep(CREEPS["brute"])
    brute.distance = 56.0

    run(world, 1)
    world.remove_tower(tower)
    hp_before_dose = brute.hp
    run(world, 20)
    assert hp_before_dose - brute.hp == 5


def test_a_shield_still_blunts_poison() -> None:
    # Armour cannot stop it and a shield can, which is what keeps the poison
    # tower from soloing the boss.
    world = make_world()
    tower = build_and_arm(world, tile=(3, 1), tower="venom")
    boss = world.spawn_creep(CREEPS["boss"])
    boss.distance = 56.0
    boss.shield_ticks = 500

    run(world, 1)
    world.remove_tower(tower)
    hp_before_dose = boss.hp
    run(world, 20)
    assert 0 < hp_before_dose - boss.hp < 5


def test_poison_refreshes_rather_than_stacking() -> None:
    world = make_world()
    build_and_arm(world, tile=(3, 1), tower="venom")
    build_and_arm(world, tile=(6, 1), tower="venom")
    grunt = world.spawn_creep(CREEPS["grunt"])
    grunt.distance = 56.0

    run(world, 1)
    assert grunt.poison_damage == 5, "two towers make it last longer, not hurt more"


def test_a_creep_the_poison_finishes_never_reaches_the_goal() -> None:
    """Why poison ticks in the sim's timers phase rather than beside the
    shooting: a dose landed a second ago has to be able to stop something
    standing on the goal tile."""
    world = make_world()
    grunt = world.spawn_creep(CREEPS["grunt"])
    grunt.hp = 4
    grunt.apply_poison(5, ticks=60, interval=1, source=7)
    grunt.distance = world.route.length - 0.1

    lives = world.lives
    run(world, 2)
    assert world.lives == lives, "it leaked instead of dying to the wound"
    assert world.creeps == []


# --- spread ------------------------------------------------------------------
def test_a_spread_tower_hits_two_different_creeps_in_one_tick() -> None:
    world = make_world()
    build_and_arm(world, tile=(3, 1), tower="twin")
    first = world.spawn_creep(CREEPS["grunt"])
    first.distance = 56.0
    second = world.spawn_creep(CREEPS["grunt"])
    second.distance = 40.0

    run(world, 1)
    assert first.hp < CREEPS["grunt"].hp
    assert second.hp < CREEPS["grunt"].hp


def test_spread_doubles_up_when_there_is_only_one_target() -> None:
    # Otherwise spread would be a downgrade against a single brute, and an
    # upgrade that is sometimes worse is a trap rather than a choice.
    world = make_world()
    build_and_arm(world, tile=(3, 1), tower="twin")
    alone = world.spawn_creep(CREEPS["grunt"])
    alone.distance = 56.0

    run(world, 1)
    assert alone.hp == CREEPS["grunt"].hp - 12  # both bullets, 6 each


def test_a_volley_costs_one_cooldown_not_two() -> None:
    world = make_world()
    tower = build_and_arm(world, tile=(3, 1), tower="twin")
    world.spawn_creep(CREEPS["grunt"]).distance = 56.0

    run(world, 1)
    assert tower.cooldown == tower.stats.cooldown


# --- the chaos cycle ---------------------------------------------------------
def test_consecutive_chaos_shots_take_different_forms() -> None:
    """Four shots, four modes, in order -- and none of it from the rng."""
    world = make_world()
    tower = build_and_arm(world, tile=(3, 1), tower="wild")
    grunt = world.spawn_creep(CREEPS["grunt"])
    grunt.hp = 10_000
    grunt.distance = 56.0

    forms = []
    for _ in range(4):
        tower.cooldown = 0
        run(world, 1)
        forms.append((grunt.is_slowed, grunt.is_poisoned))
        # Undo the riders so each tick's finding is about that tick's shot.
        grunt.slow_ticks = 0
        grunt.clear_poison()

    assert forms[2][0], "the third shot should have been the chill"
    assert forms[3][1], "the fourth should have been the plague"
    assert not any(slowed for slowed, _ in forms[:2])


def test_a_chaos_volley_sends_several_modes_at_once() -> None:
    world = make_world()
    tower = build_and_arm(world, tile=(3, 1), tower="wild")
    tower.levels["spread"] = 0
    tower.stats = tower.type.stats_for({})
    # Two bullets: mode 0 (blast) and mode 1 (lance), from one volley.
    assert tower.stats_for_shot(0).splash > 0
    assert tower.stats_for_shot(1).pierce > 0
    assert tower.stats_for_shot(0).pierce == 0
