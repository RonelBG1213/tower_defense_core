"""Gold, and whether the game lets you spend it.

Every check returns a *reason for refusing*, and the tests assert on the reason,
not just on the refusal -- the string is what the HUD shows, and a build that
silently does nothing reads as a broken game.
"""

from __future__ import annotations

import pytest

from tower_defense_core.game import command, economy
from tower_defense_core.game.events import EventKind
from tower_defense_core.game.sim import step
from tower_defense_core.game.towers import SELL_REFUND

from .helpers import TOWERS, make_level, make_world, run


def only_event(world, kind):
    matches = [e for e in world.events if e.kind is kind]
    assert matches, f"expected a {kind} event, got {[e.kind for e in world.events]}"
    return matches[0]


# --- the pure checks ---------------------------------------------------------
def test_building_off_a_plot_is_refused() -> None:
    world = make_world()
    # (1, 1) is grass, (2, 2) is path, (0, 0) is rock.
    for tile in [(1, 1), (2, 2), (0, 0), (999, 999)]:
        refusal = economy.check_build(
            world.level, {}, 100, tile, TOWERS["arrow"], "arrow"
        )
        assert refusal == "you can only build on a plot", tile


def test_building_on_a_taken_plot_is_refused() -> None:
    world = make_world()
    tower = world.place_tower((3, 1), TOWERS["arrow"])
    refusal = economy.check_build(
        world.level, {(3, 1): tower}, 100, (3, 1), TOWERS["arrow"], "arrow"
    )
    assert refusal == "that plot is taken"


def test_building_without_the_gold_says_both_numbers() -> None:
    world = make_world()
    refusal = economy.check_build(
        world.level, {}, 3, (3, 1), TOWERS["arrow"], "arrow"
    )
    assert "costs 10" in refusal and "you have 3" in refusal


def test_an_unknown_tower_is_refused_by_name() -> None:
    world = make_world()
    refusal = economy.check_build(world.level, {}, 100, (3, 1), None, "trebuchet")
    assert "trebuchet" in refusal


def test_a_legal_build_returns_no_reason() -> None:
    world = make_world()
    assert economy.check_build(world.level, {}, 100, (3, 1), TOWERS["arrow"], "arrow") is None


def test_upgrading_nothing_is_refused() -> None:
    assert economy.check_upgrade(None, 100, "damage") == "there is no tower there"


def test_upgrading_a_tower_that_sells_nothing_is_refused() -> None:
    world = make_world()
    tower = world.place_tower((3, 1), TOWERS["beam"])  # sells no tracks at all
    assert "no damage upgrades" in economy.check_upgrade(tower, 1000, "damage")
    assert tower.cheapest_upgrade() is None


def test_upgrading_a_maxed_track_is_refused_by_name() -> None:
    world = make_world()
    tower = world.place_tower((3, 1), TOWERS["arrow"])
    tower.levels["speed"] = 1  # its only speed level
    assert "fire rate is already maxed" in economy.check_upgrade(tower, 1000, "speed")
    # ...and the other tracks are still open, which is the whole point of three.
    assert economy.check_upgrade(tower, 1000, "damage") is None


def test_an_unknown_track_is_refused() -> None:
    world = make_world()
    tower = world.place_tower((3, 1), TOWERS["arrow"])
    assert "not an upgrade track" in economy.check_upgrade(tower, 1000, "luck")


def test_a_track_you_cannot_afford_is_refused() -> None:
    world = make_world()
    tower = world.place_tower((3, 1), TOWERS["arrow"])
    assert "costs 30" in economy.check_upgrade(tower, 5, "spread")


def test_selling_nothing_is_refused() -> None:
    assert economy.check_sell(None) == "there is no tower there"


def test_an_unknown_policy_is_refused() -> None:
    world = make_world()
    tower = world.place_tower((3, 1), TOWERS["arrow"])
    assert "not a targeting policy" in economy.check_policy(tower, "vibes")


def test_starting_a_wave_that_is_already_running_is_refused() -> None:
    assert economy.check_start_wave(0, 3, wave_running=True) == "a wave is already in progress"


def test_starting_a_wave_when_there_are_none_left_is_refused() -> None:
    assert economy.check_start_wave(3, 3, wave_running=False) == "there are no waves left"


# --- the early-call bonus ----------------------------------------------------
def test_calling_a_wave_early_pays_by_the_second() -> None:
    assert economy.early_bonus(0) == 0
    assert economy.early_bonus(-30) == 0
    assert economy.early_bonus(60) == 1
    assert economy.early_bonus(300) == 5


def test_the_early_bonus_is_capped() -> None:
    # So a player who leaves map one fully built and calls eight waves back to
    # back cannot buy the rest of the campaign with saved seconds.
    assert economy.early_bonus(60 * 10_000) == 25


# --- through the sim ---------------------------------------------------------
def test_a_build_command_spends_the_gold_and_places_the_tower() -> None:
    world = make_world(gold=100)
    step(world, command.build((3, 1), "arrow"))

    assert world.gold == 100 - TOWERS["arrow"].build_cost
    assert world.tower_at((3, 1)) is not None
    assert only_event(world, EventKind.BUILD).amount == TOWERS["arrow"].build_cost


def test_a_refused_build_spends_nothing_and_says_why() -> None:
    world = make_world(gold=100)
    step(world, command.build((2, 2), "arrow"))  # on the path

    assert world.gold == 100
    assert world.tower_at((2, 2)) is None
    assert only_event(world, EventKind.REFUSED).reason == "you can only build on a plot"


def test_upgrading_a_named_track_spends_and_applies_it() -> None:
    world = make_world(gold=100)
    step(world, command.build((3, 1), "arrow"))
    gold_after_build = world.gold
    step(world, command.upgrade((3, 1), "spread"))

    tower = world.tower_at((3, 1))
    assert tower.level("spread") == 1
    assert tower.stats.shots == 2
    assert world.gold == gold_after_build - 30


def test_a_bare_upgrade_buys_the_cheapest_track() -> None:
    """What clicking a tower does. Arrow's cheapest is speed (12), not the
    damage level (15) or the spread one (30)."""
    world = make_world(gold=100)
    step(world, command.build((3, 1), "arrow"))
    gold_after_build = world.gold
    step(world, command.upgrade((3, 1)))

    tower = world.tower_at((3, 1))
    assert tower.levels == {"speed": 1}
    assert world.gold == gold_after_build - 12


def test_the_three_tracks_are_bought_independently() -> None:
    world = make_world(gold=200)
    step(world, command.build((3, 1), "arrow"))
    for track in ("damage", "spread", "damage"):
        step(world, command.upgrade((3, 1), track))

    tower = world.tower_at((3, 1))
    assert tower.levels == {"damage": 2, "spread": 1}
    assert tower.total_level == 3
    assert tower.stats.damage == 14 and tower.stats.shots == 2
    # Untouched, and still buyable.
    assert tower.stats.cooldown == 20 and tower.can_upgrade("speed")


def test_an_upgrade_is_not_a_free_extra_shot() -> None:
    # The new cooldown is paid before the first shot at the new rate.
    world = make_world(gold=100)
    step(world, command.build((3, 1), "arrow"))
    tower = world.tower_at((3, 1))
    tower.cooldown = 0
    step(world, command.upgrade((3, 1), "speed"))
    assert tower.cooldown >= tower.stats.cooldown


def test_selling_refunds_a_fraction_and_frees_the_plot() -> None:
    world = make_world(gold=100)
    step(world, command.build((3, 1), "arrow"))
    step(world, command.upgrade((3, 1), "damage"))
    invested = TOWERS["arrow"].invested({"damage": 1})
    before = world.gold

    step(world, command.sell((3, 1)))
    assert world.gold == before + int(invested * SELL_REFUND)
    assert world.tower_at((3, 1)) is None
    # ...and the plot can be rebuilt on.
    step(world, command.build((3, 1), "arrow"))
    assert world.tower_at((3, 1)) is not None


def test_selling_never_returns_more_than_was_spent() -> None:
    # Otherwise build-and-sell is a money printer.
    world = make_world(gold=100)
    start = world.gold
    step(world, command.build((3, 1), "arrow"))
    step(world, command.sell((3, 1)))
    assert world.gold < start


def test_setting_a_policy_sticks() -> None:
    world = make_world(gold=100)
    step(world, command.build((3, 1), "arrow"))
    step(world, command.set_policy((3, 1), "last"))
    assert world.tower_at((3, 1)).target_policy == "last"


def test_calling_a_wave_early_starts_it_and_pays_the_bonus() -> None:
    world = make_world(gold=0)
    assert not world.wave_running
    step(world, command.start_wave())

    assert world.wave_running
    assert world.gold > 0, "calling a full interwave gap early should pay something"


def test_clearing_a_wave_pays_its_bounty() -> None:
    world = make_world(gold=0)
    step(world, command.start_wave())
    world.gold = 0  # ignore the early-call bonus for this assertion

    for _ in range(6000):
        step(world)
        if world.wave_index > 0:
            break
    assert world.wave_index == 1
    # Three grunts leaked, at 0 bounty each, plus the wave's 10.
    assert world.gold >= world.level.waves[0].bounty


# --- the opening purse -------------------------------------------------------
# Not a check the sim makes -- it is a claim about a stage, asked by
# tools/make_level.py when a stage is written and again by game/difficulty.py
# when a difficulty scales the purse it was written with.
def test_a_purse_that_cannot_buy_a_board_is_refused() -> None:
    """The dearest tower plus two of the cheapest, or the stage opens dead.

    Gold does not carry between stages, so a purse covering only the expensive
    tower means wave 1 is met by a single turret and the leak is the price
    list's fault rather than the player's.
    """
    costs = sorted(t.build_cost for t in TOWERS.values())
    needed = costs[-1] + costs[0] * 2

    assert economy.opening_purse_problems(make_level(gold=needed), TOWERS) == []

    problems = economy.opening_purse_problems(make_level(gold=needed - 1), TOWERS)
    assert len(problems) == 1
    assert str(needed) in problems[0]
    assert "cannot" in problems[0]


def test_the_purse_rule_says_nothing_about_a_two_tower_palette() -> None:
    """"The dearest plus two of the cheapest" stops describing a board below
    three towers, and a rule that has stopped meaning anything should be quiet
    rather than confidently wrong."""
    pair = {key: TOWERS[key] for key in ("arrow", "beam")}
    assert economy.opening_purse_problems(make_level(gold=1), pair) == []
