"""One tick of the world, and the properties the whole game rests on."""

from __future__ import annotations

import pytest

from tower_defense_core.core.level import Wave, WaveSpec
from tower_defense_core.game import command
from tower_defense_core.game.events import EventKind
from tower_defense_core.game.sim import Accumulator, step
from tower_defense_core.game.world import INTERWAVE_TICKS, Outcome

from .helpers import CREEPS, TOWERS, make_level, make_world, run, run_until


ONE_GRUNT = (Wave(groups=(WaveSpec("grunt", count=1, spacing=30),), bounty=10),)


# --- determinism -------------------------------------------------------------
def fingerprint(world) -> tuple:
    """Everything about a world that a replay must reproduce exactly."""
    return (
        world.tick,
        world.gold,
        world.lives,
        world.wave_index,
        world.outcome,
        tuple(sorted((c.id, round(c.distance, 9), c.hp) for c in world.creeps)),
        tuple(
            sorted(
                (t.id, t.total_level, t.shots_fired, t.cooldown) for t in world.towers
            )
        ),
        tuple(sorted((p.id, p.pos.rounded()) for p in world.projectiles)),
    )


def scripted(world, ticks: int = 1500) -> list[tuple]:
    """Play a fixed script and log the world every tick."""
    script = {
        5: command.build((3, 1), "arrow"),
        9: command.build((6, 1), "ice"),
        60: command.build((9, 1), "splash"),
        120: command.start_wave(),
        400: command.upgrade((3, 1)),
        900: command.sell((6, 1)),
    }
    return [
        (step(world, script.get(tick, command.NOTHING)), fingerprint(world))[1]
        for tick in range(ticks)
    ]


def test_the_same_script_replays_identically() -> None:
    """The single property everything else is built on.

    Fixed timestep plus a seeded rng plus deterministic tie-breaks. If this ever
    fails, every balance number in the README is a coin toss and every combat
    test in this suite is flaky rather than wrong.
    """
    assert scripted(make_world(seed=7)) == scripted(make_world(seed=7))


def test_the_log_is_not_trivially_constant() -> None:
    # Guards the test above from passing because nothing ever happens.
    log = scripted(make_world(seed=7))
    assert len(set(log)) > 100


# --- movement and leaks ------------------------------------------------------
def test_a_creep_walks_its_speed_each_tick() -> None:
    world = make_world()
    creep = world.spawn_creep(CREEPS["grunt"])
    run(world, 10)
    assert creep.distance == pytest.approx(10 * CREEPS["grunt"].speed)


def test_world_pos_is_resolved_from_distance_every_tick() -> None:
    world = make_world()
    creep = world.spawn_creep(CREEPS["grunt"])
    run(world, 40)
    assert creep.world_pos == pytest.approx(world.route.point_at(creep.distance))


def test_a_slowed_creep_covers_less_ground() -> None:
    world = make_world()
    fast = world.spawn_creep(CREEPS["grunt"])
    slow = world.spawn_creep(CREEPS["grunt"])
    slow.apply_slow(0.5, ticks=1000)

    run(world, 50)
    assert slow.distance == pytest.approx(fast.distance * 0.5)


def test_reaching_the_goal_costs_exactly_one_life() -> None:
    world = make_world(lives=10)
    creep = world.spawn_creep(CREEPS["grunt"])
    creep.distance = world.route.length - 1.0

    run(world, 5)
    assert world.lives == 9
    assert creep not in world.creeps


def test_a_boss_leak_costs_what_its_data_says() -> None:
    world = make_world(lives=10)
    boss = world.spawn_creep(CREEPS["boss"])
    boss.distance = world.route.length - 0.1

    run(world, 3)
    assert world.lives == 10 - CREEPS["boss"].leak_cost


def test_a_leaked_creep_cannot_be_shot_on_the_way_out() -> None:
    """Removed in the leak phase, before towers fire.

    A kill landing on something that has already cost a life would pay a bounty
    for nothing -- the player would be refunded for failing.
    """
    world = make_world(lives=10)
    tower = world.place_tower((9, 1), TOWERS["beam"])
    tower.cooldown = 0
    creep = world.spawn_creep(CREEPS["grunt"])
    creep.distance = world.route.length - 0.1
    gold_before = world.gold

    step(world)
    assert world.lives == 9
    assert world.gold == gold_before
    assert not any(e.kind is EventKind.KILL for e in world.events)


# --- waves -------------------------------------------------------------------
def test_the_first_wave_arrives_after_the_build_gap() -> None:
    world = make_world()
    assert not world.wave_running
    run(world, INTERWAVE_TICKS - 1)
    assert not world.wave_running
    step(world)
    assert world.wave_running


def test_a_wave_is_only_over_once_the_board_is_empty() -> None:
    world = make_world(level=make_level(waves=ONE_GRUNT))
    run_until(world, lambda w: w.wave_running)
    run_until(world, lambda w: bool(w.creeps))

    assert world.schedule.all_released
    assert world.wave_index == 0, "the wave is not over while a creep is walking"

    run_until(world, lambda w: w.wave_index == 1)


def test_clearing_the_last_wave_wins_the_map() -> None:
    world = make_world(level=make_level(waves=ONE_GRUNT, lives=10))
    run_until(world, lambda w: w.outcome is not Outcome.RUNNING, limit=6000)
    # The grunt leaks (there are no towers), but one life is not ten.
    assert world.outcome is Outcome.WON
    assert world.lives == 9


def test_running_out_of_lives_loses_the_map() -> None:
    world = make_world(level=make_level(waves=ONE_GRUNT, lives=1))
    run_until(world, lambda w: w.outcome is not Outcome.RUNNING, limit=6000)
    assert world.outcome is Outcome.LOST


def test_a_loss_on_the_last_creep_reads_as_a_loss_not_a_win() -> None:
    """Losing is judged before winning.

    A final creep that leaks and takes the last life must not read as "the board
    is empty, well done".
    """
    world = make_world(level=make_level(waves=ONE_GRUNT, lives=1))
    run_until(world, lambda w: bool(w.creeps), limit=2000)
    world.creeps[0].distance = world.route.length - 0.1

    run_until(world, lambda w: w.outcome is not Outcome.RUNNING, limit=100)
    assert world.outcome is Outcome.LOST


def test_the_wave_number_reads_sensibly_before_and_during_a_wave() -> None:
    world = make_world(level=make_level(waves=ONE_GRUNT * 3))
    assert world.wave_number == 1  # the wave you are about to face
    run_until(world, lambda w: w.wave_running)
    assert world.wave_number == 1  # ...and the one you are facing


# --- the boss shield ---------------------------------------------------------
def test_the_boss_opens_unshielded_then_shields_on_its_period() -> None:
    world = make_world()
    boss = world.spawn_creep(CREEPS["boss"])
    assert not boss.is_shielded

    run_until(world, lambda w: boss.is_shielded, limit=200)
    assert world.tick == CREEPS["boss"].shield_period

    run_until(world, lambda w: not boss.is_shielded, limit=200)


def test_a_shield_halves_what_gets_through() -> None:
    world = make_world()
    tower = world.place_tower((3, 1), TOWERS["beam"])
    boss = world.spawn_creep(CREEPS["boss"])
    boss.distance = 56.0
    boss.world_pos = world.route.point_at(boss.distance)

    # damage 20, pierce 10 vs armour 4 -> 20 through; halved by the shield.
    tower.cooldown = 0
    step(world)
    unshielded_hit = next(e for e in world.events if e.kind is EventKind.HIT).amount

    boss.shield_ticks = 100
    tower.cooldown = 0
    step(world)
    shielded_hit = next(e for e in world.events if e.kind is EventKind.HIT).amount

    assert shielded_hit == unshielded_hit // 2


def test_shield_transitions_are_announced() -> None:
    world = make_world()
    world.spawn_creep(CREEPS["boss"])
    run_until(
        world,
        lambda w: any(e.kind is EventKind.SHIELD_UP for e in w.events),
        limit=200,
    )


# --- commands and ordering ---------------------------------------------------
def test_a_tower_built_this_tick_does_not_fire_this_tick() -> None:
    # Otherwise dropping a tower on a creep is an instant-cast spell.
    world = make_world(gold=100)
    world.spawn_creep(CREEPS["grunt"]).distance = 56.0

    step(world, command.build((3, 1), "beam"))
    assert not any(e.kind is EventKind.SHOOT for e in world.events)


def test_events_are_cleared_each_tick_rather_than_accumulating() -> None:
    world = make_world(gold=100)
    step(world, command.build((3, 1), "arrow"))
    assert world.events
    step(world)
    assert not any(e.kind is EventKind.BUILD for e in world.events)


def test_draining_events_hands_them_over_once() -> None:
    world = make_world(gold=100)
    step(world, command.build((3, 1), "arrow"))
    drained = world.drain_events()
    assert drained
    assert world.drain_events() == []


def test_commands_are_ignored_once_the_map_is_decided() -> None:
    world = make_world(level=make_level(waves=ONE_GRUNT, lives=1), gold=500)
    run_until(world, lambda w: w.outcome is not Outcome.RUNNING, limit=6000)
    step(world, command.build((3, 1), "arrow"))
    assert world.tower_at((3, 1)) is None


# --- the accumulator ---------------------------------------------------------
def test_the_accumulator_pays_out_whole_ticks() -> None:
    accumulator = Accumulator(dt=1 / 60, max_frame=0.25)
    assert accumulator.ticks_for(1 / 60) == 1
    assert accumulator.ticks_for(0.5 / 60) == 0
    assert accumulator.ticks_for(0.6 / 60) == 1


def test_a_long_stall_is_clamped_rather_than_replayed() -> None:
    # Without this, dragging the window for two seconds queues 120 ticks and
    # leaks a wave the player never saw arrive.
    accumulator = Accumulator(dt=1 / 60, max_frame=0.25)
    assert accumulator.ticks_for(10.0) == 15


def test_frame_rate_does_not_change_the_outcome() -> None:
    """A map resolves identically at 30fps and at 240."""
    def play(frame_seconds: float) -> tuple:
        world = make_world(seed=3)
        accumulator = Accumulator()
        ticks_done = 0
        while ticks_done < 900:
            for _ in range(accumulator.ticks_for(frame_seconds)):
                cmd = command.build((3, 1), "arrow") if ticks_done == 30 else command.NOTHING
                step(world, cmd)
                ticks_done += 1
                if ticks_done >= 900:
                    break
        return fingerprint(world)

    assert play(1 / 30) == play(1 / 240)
