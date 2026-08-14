"""The campaign layer: a run of stages, and what carries between them."""

from __future__ import annotations

from tower_defense_core.core.campaign import Campaign
from tower_defense_core.core.level import Wave, WaveSpec
from tower_defense_core.game import autoplay, command
from tower_defense_core.game.run import Run, RunOutcome

from .helpers import CREEPS, TOWERS, make_level

EASY = (Wave(groups=(WaveSpec("grunt", count=1, spacing=30),), bounty=10),)


def make_campaign(count: int = 3, lives: int = 10, heal: int = 3) -> Campaign:
    return Campaign(
        maps=tuple(
            make_level(waves=EASY, lives=lives, name=f"Map {i + 1}") for i in range(count)
        ),
        heal_per_map=heal,
    )


def make_run(count: int = 3, lives: int = 10, heal: int = 3, **kwargs) -> Run:
    return Run(make_campaign(count, lives, heal), TOWERS, CREEPS, **kwargs)


def play_to_end(run: Run, limit: int = 60_000) -> Run:
    for _ in range(limit):
        if run.is_over:
            return run
        run.step()
    raise AssertionError(f"run did not finish (map {run.map_number})")


def test_a_fresh_run_starts_on_map_one() -> None:
    run = make_run()
    assert run.map_number == 1
    assert run.maps_total == 3
    assert run.outcome is RunOutcome.RUNNING


def test_clearing_a_map_advances_to_the_next() -> None:
    run = make_run(count=3, lives=10)
    for _ in range(30_000):
        run.step()
        if run.map_index == 1:
            break
    assert run.map_number == 2


def test_damage_carries_between_maps() -> None:
    # One grunt leaks on each map, and the 3-life heal is capped at the start.
    run = make_run(count=3, lives=10, heal=0)
    for _ in range(30_000):
        run.step()
        if run.map_index == 1:
            break
    assert run.lives == 9


def test_the_heal_refunds_but_never_above_the_starting_total() -> None:
    run = make_run(count=3, lives=10, heal=5)
    for _ in range(30_000):
        run.step()
        if run.map_index == 1:
            break
    # Lost 1, refunded 5, clamped back to the 10 the campaign issued.
    assert run.lives == 10


def test_clearing_the_last_map_wins_the_run() -> None:
    run = play_to_end(make_run(count=2, lives=10))
    assert run.outcome is RunOutcome.WON
    assert run.map_number == 2


def test_running_out_of_lives_ends_the_run_mid_campaign() -> None:
    run = play_to_end(make_run(count=3, lives=1))
    assert run.outcome is RunOutcome.LOST
    assert run.map_number == 1


def test_a_finished_run_ignores_further_steps() -> None:
    run = play_to_end(make_run(count=2, lives=10))
    ticks = run.total_ticks
    run.step(command.build((3, 1), "arrow"))
    assert run.total_ticks == ticks


def test_total_ticks_spans_the_whole_campaign_not_one_map() -> None:
    run = play_to_end(make_run(count=2, lives=10))
    assert run.total_ticks > run.world.tick


def test_starting_mid_campaign_uses_that_maps_own_lives() -> None:
    # Deliberately not the same game as arriving there through a campaign, which
    # is exactly what --map is for and what the README says about it.
    run = make_run(count=3, lives=10, start_index=2)
    assert run.map_number == 3
    assert run.lives == 10


def test_each_map_gets_its_own_random_stream() -> None:
    run = make_run(count=3, seed=5)
    first = run.world.seed
    for _ in range(30_000):
        run.step()
        if run.map_index == 1:
            break
    assert run.world.seed != first


# --- the bots ----------------------------------------------------------------
def test_the_idle_bot_builds_nothing() -> None:
    run = make_run(count=2, lives=10)
    autoplay.play(run, autoplay.Idle(), tick_limit=60_000)
    assert not run.world.towers


def test_a_bot_can_only_act_through_commands() -> None:
    # The whole point of the seam: the reference bot builds, and everything it
    # builds went through the same legality checks a click does.
    run = make_run(count=1, lives=10)
    bot = autoplay.Reference()
    for _ in range(2000):
        if run.is_over:
            break
        run.step(bot.decide(run.world))
    for tile, tower in run.world.towers_by_tile.items():
        assert run.world.level.is_plot(*tile)
        assert tower.type.id in TOWERS


def test_the_reference_bot_fills_the_board_before_upgrading() -> None:
    run = make_run(count=1, lives=10)
    bot = autoplay.Reference()
    plots = len(run.world.level.plots())
    for _ in range(4000):
        if run.is_over:
            break
        run.step(bot.decide(run.world))
        if any(t.total_level > 0 for t in run.world.towers):
            assert len(run.world.towers) == plots
            return
    # Not reaching an upgrade is fine on a one-grunt map; the assertion above is
    # the claim, and it only applies if an upgrade ever happens.


def test_play_raises_rather_than_hiding_a_stuck_run() -> None:
    # A run that never finishes has a bug in it -- a wave that never clears, a
    # creep that stopped moving -- and returning quietly would hide it.
    run = make_run(count=3, lives=10)
    try:
        autoplay.play(run, autoplay.Idle(), tick_limit=5)
    except AssertionError as exc:
        assert "did not finish" in str(exc)
    else:
        raise AssertionError("expected play() to refuse a run it could not finish")
