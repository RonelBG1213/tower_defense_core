"""The shipped game, played end to end by bots. The slowest tests here, and the
only ones that use `data/*.json` and `levels/*.json` rather than test content.

These pin the three brackets `tools/balance.py` reports. Two scopes, because
they fail independently: a campaign can be unwinnable while every map is fine
alone (the between-map heal is too small), and every map can be fine while the
campaign never gets tense (the heal is too large).

Fewer seeds than the tool uses -- the tool is for tuning, this is for catching a
change that broke the game. If one of these fails, run
`python tools/balance.py --seeds 16` and read the per-map table.
"""

from __future__ import annotations

import pytest

from tower_defense_core import config
from tower_defense_core.core import campaign_io
from tower_defense_core.core.campaign import Campaign
from tower_defense_core.game import autoplay
from tower_defense_core.game.creeps import load_creeps
from tower_defense_core.game.run import Run, RunOutcome
from tower_defense_core.game.towers import load_towers

#: Kept low because each seed is a whole four-map campaign simulated tick by
#: tick, and the suite has to stay quick enough to run on every change. The
#: tuning tool sweeps wider; this is a tripwire, not a measurement.
SEEDS = 2


@pytest.fixture(scope="module")
def content():
    if not (config.LEVELS_DIR / "campaign.json").exists():
        pytest.skip("no maps built yet -- run `python tools/make_level.py`")
    campaign = campaign_io.load(config.LEVELS_DIR / "campaign.json")
    return campaign, load_towers(config.TOWERS_DATA), load_creeps(config.CREEPS_DATA)


def play(campaign, towers, creeps, bot, seed: int) -> Run:
    run = Run(campaign, towers, creeps, seed=seed)
    autoplay.play(run, bot)
    return run


@pytest.fixture(scope="module")
def reference_runs(content) -> list[Run]:
    """One reference campaign per seed, played once and shared.

    Module-scoped because two tests below ask different questions of the same
    runs, and a full campaign is far too expensive to replay for each.
    """
    campaign, towers, creeps = content
    return [
        play(campaign, towers, creeps, autoplay.Reference(seed), seed)
        for seed in range(SEEDS)
    ]


# --- the shipped content is loadable and fair --------------------------------
def test_the_shipped_campaign_is_playable(content) -> None:
    campaign, _towers, creeps = content
    assert campaign.problems(frozenset(creeps)) == []


def test_there_are_four_maps_and_the_last_one_sends_the_warlord(content) -> None:
    campaign, _towers, _creeps = content
    assert len(campaign) == 4
    final = campaign[-1].waves[-1]
    assert any(group.creep_id == "warlord" for group in final.groups)


def test_every_map_can_afford_two_towers_on_arrival(content) -> None:
    """Gold does not carry, so every map opens cold.

    A purse covering only the dearest tower means a player who opens with one
    faces wave 1 alone -- a leak caused by the price list rather than by
    anything they did. `tools/make_level.py` refuses to write such a map; this
    catches the same thing after a rebalance of `data/towers.json`.
    """
    campaign, towers, _creeps = content
    costs = sorted(t.build_cost for t in towers.values())
    for level in campaign.maps:
        assert level.starting_gold >= costs[-1] + costs[0], level.name


# --- the floor ---------------------------------------------------------------
def test_the_reference_bot_clears_the_campaign(reference_runs) -> None:
    """The floor. If a competent unhurried player cannot win, the game is unfair.

    Each seed is a different opening build and a different board -- see the note
    at the top of game/autoplay.py for why the seed varies the bot rather than
    the sim.
    """
    for seed, run in enumerate(reference_runs):
        assert run.outcome is RunOutcome.WON, (
            f"seed {seed} fell over on map {run.map_number} "
            f"({run.world.level.name}) wave {run.world.wave_number}"
        )


@pytest.mark.parametrize("map_index", range(4))
def test_every_map_clears_on_its_own(content, map_index: int) -> None:
    """Isolates map difficulty from the carry-over.

    A campaign that fails while every map passes here means the between-map heal
    is too small; the reverse means it is too large.
    """
    campaign, towers, creeps = content
    if map_index >= len(campaign):
        pytest.skip("fewer maps than expected")
    solo = Campaign(maps=(campaign[map_index],), heal_per_map=campaign.heal_per_map)
    for seed in range(SEEDS):
        run = play(solo, towers, creeps, autoplay.Reference(seed), seed)
        assert run.outcome is RunOutcome.WON, (
            f"{campaign[map_index].name} lost on seed {seed} at wave "
            f"{run.world.wave_number}"
        )


def test_winning_still_costs_something(content, reference_runs) -> None:
    """Only the floor and the game is unfair; only the ceiling and there is no game.

    A reference run that finishes untouched on every seed means the waves are
    decoration.
    """
    campaign, _towers, _creeps = content
    finishes = [run.lives for run in reference_runs]
    assert min(finishes) < campaign.starting_lives, (
        f"every seed finished untouched ({finishes}) -- the campaign is not a fight"
    )


# --- the ceiling -------------------------------------------------------------
@pytest.fixture(scope="module")
def greedy_run(content) -> Run:
    """One greedy campaign. Only one, because Greedy has nothing to vary --
    it builds the same tower on every plot in the same order, so a second seed
    would replay the first exactly."""
    campaign, towers, creeps = content
    return play(campaign, towers, creeps, autoplay.Greedy(), 0)


def test_spamming_the_cheapest_tower_loses(greedy_run) -> None:
    """The ceiling. If a wall of arrows wins, tower choice is decoration.

    Armour is what makes this true: a 4-damage arrow into armour 7 is the
    1-damage floor, so twenty of them still cannot kill a brute in the time it
    takes to walk past.
    """
    assert greedy_run.outcome is RunOutcome.LOST


def test_the_greedy_bot_still_gets_a_long_way(greedy_run) -> None:
    """It should lose late, not immediately.

    A ceiling bot that dies on map 1 is not measuring the ceiling -- it would
    mean the early game is too hard rather than that the late game is
    discerning. Arrows are supposed to carry you a long way and then stop.
    """
    assert greedy_run.map_number >= 3, f"greedy died on map {greedy_run.map_number}"


# --- the sanity check --------------------------------------------------------
def test_building_nothing_loses_almost_immediately(content) -> None:
    """Guards the suite from passing on a game with no enemies in it."""
    campaign, towers, creeps = content
    run = play(campaign, towers, creeps, autoplay.Idle(), 0)
    assert run.outcome is RunOutcome.LOST
    assert run.map_number == 1
    assert run.total_ticks < 60 * config.TICKS_PER_SEC
