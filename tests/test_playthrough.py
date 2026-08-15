"""The shipped game, played end to end by bots. The slowest tests here, and the
only ones that use `data/*.json` and `levels/*.json` rather than test content.

These pin the three brackets `tools/balance.py` reports. Two scopes, because
they fail independently: a campaign can be unwinnable while every stage is fine
alone (the between-stage heal is too small), and every stage can be fine while
the campaign never gets tense (the heal is too large).

Fewer seeds than the tool uses -- the tool is for tuning, this is for catching a
change that broke the game. Twenty stages made that trade sharper than it was at
four: one seed of the whole campaign is a quarter of a million ticks. So the
seeds went to the *campaign* scope, where a run touches every stage anyway, and
the standalone scope covers all twenty stages at one seed each rather than a
handful of stages at several. If one of these fails, run
`python tools/balance.py --seeds 8` and read the per-stage table.
"""

from __future__ import annotations

import pytest

from tower_defense_core import config
from tower_defense_core.core import campaign_io
from tower_defense_core.core.campaign import Campaign
from tower_defense_core.game import autoplay, economy
from tower_defense_core.game.creeps import load_creeps
from tower_defense_core.game.difficulty import load_difficulties
from tower_defense_core.game.run import Run, RunOutcome
from tower_defense_core.game.towers import load_towers

#: Whole campaigns, each one twenty stages simulated tick by tick. Two, because
#: a seed varies the bot's opening and its plot choices, and one opening proves
#: nothing about the others.
SEEDS = 2

#: Seeds per stage in the standalone scope. One, because the coverage that
#: matters there is *every stage*, not every opening -- the openings are what
#: the campaign scope above is for.
STAGE_SEEDS = 1

STAGES = 20

#: Every test in this module plays whole campaigns and is marked `slow`, so a
#: tight edit loop can run `python -m pytest -m "not slow"` and skip the lot.
#: The default is still to run them: a bracket nobody runs is already broken.
pytestmark = pytest.mark.slow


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

    Module-scoped because several tests below ask different questions of the
    same runs, and a twenty-stage campaign is far too expensive to replay for
    each of them.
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


def test_there_are_twenty_stages_and_the_last_sends_the_warlord(content) -> None:
    campaign, _towers, _creeps = content
    assert len(campaign) == STAGES
    final = campaign[-1].waves[-1]
    assert any(group.creep_id == "warlord" for group in final.groups)


def test_the_campaign_gets_harder_as_it_goes(content) -> None:
    """Not a tautology -- the waves come out of a curve in `make_level.py`, and
    a curve is exactly the sort of thing that can sag in the middle without
    anybody noticing. Compared in thirds rather than stage by stage, because
    one stage may reasonably be a breather after a boss."""
    campaign, _towers, _creeps = content

    def creeps_in(level) -> int:
        return sum(wave.creep_count for wave in level.waves)

    thirds = [
        sum(creeps_in(level) for level in campaign.maps[start:start + 6])
        for start in (0, 7, 14)
    ]
    assert thirds[0] < thirds[1] < thirds[2], thirds


def test_every_stage_can_afford_a_real_board_on_arrival(content) -> None:
    """Gold does not carry, so every stage opens cold.

    A purse covering only the dearest tower means a player who opens with one
    faces wave 1 nearly alone -- a leak caused by the price list rather than by
    anything they did. `tools/make_level.py` refuses to write such a stage; this
    catches the same thing after a rebalance of `data/towers.json`.
    """
    campaign, towers, _creeps = content
    for level in campaign.maps:
        assert economy.opening_purse_problems(level, towers) == [], level.name


# --- the floor ---------------------------------------------------------------
def test_the_reference_bot_clears_the_campaign(reference_runs) -> None:
    """The floor. If a competent unhurried player cannot win, the game is unfair.

    Each seed is a different opening build and a different board -- see the note
    at the top of game/autoplay.py for why the seed varies the bot rather than
    the sim.
    """
    for seed, run in enumerate(reference_runs):
        assert run.outcome is RunOutcome.WON, (
            f"seed {seed} fell over on stage {run.map_number} "
            f"({run.world.level.name}) wave {run.world.wave_number}"
        )


def test_the_reference_bot_buys_more_than_one_kind_of_upgrade(reference_runs) -> None:
    """Three tracks that a full campaign only ever spends on one of are not
    three tracks. The bot buys purely on price, so this is a claim about the
    *prices*: they have to interleave, or two of the tracks are decoration.
    """
    tracks = {
        track
        for run in reference_runs
        for tower in run.world.towers
        for track, level in tower.levels.items()
        if level > 0
    }
    assert len(tracks) >= 2, f"a whole campaign only ever bought {tracks}"


@pytest.mark.parametrize("stage_index", range(STAGES))
def test_every_stage_clears_on_its_own(content, stage_index: int) -> None:
    """Isolates stage difficulty from the carry-over.

    A campaign that fails while every stage passes here means the between-stage
    heal is too small; the reverse means it is too large.
    """
    campaign, towers, creeps = content
    if stage_index >= len(campaign):
        pytest.skip("fewer stages than expected")
    solo = Campaign(maps=(campaign[stage_index],), heal_per_map=campaign.heal_per_map)
    for seed in range(STAGE_SEEDS):
        run = play(solo, towers, creeps, autoplay.Reference(seed), seed)
        assert run.outcome is RunOutcome.WON, (
            f"{campaign[stage_index].name} lost on seed {seed} at wave "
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
    """It should lose in the middle of the campaign, not at the start.

    A ceiling bot that dies on stage 1 is not measuring the ceiling -- it would
    mean the early game is too hard rather than that the late game is
    discerning. Arrows are supposed to carry you a long way and then stop, and
    with twenty stages "a long way" is worth stating as more than a couple.
    """
    assert greedy_run.map_number >= 5, f"greedy died on stage {greedy_run.map_number}"


# --- the difficulties ---------------------------------------------------------
# One seed per tier. The coverage that matters here is *every tier*, not every
# opening -- the openings are what the campaign scope above is for -- and a whole
# extra campaign per seed per tier is the most expensive thing this suite could
# buy. `tools/balance.py --difficulty all --seeds 8` is the real measurement.
@pytest.fixture(scope="module")
def tiers():
    return load_difficulties(config.DIFFICULTY_DATA)


@pytest.fixture(scope="module")
def outer_tier_runs(content, tiers) -> dict[str, Run]:
    """A reference campaign on the easiest and hardest tiers.

    Normal is not replayed here -- it is `reference_runs`, which is the same
    thing by construction, because Normal is the identity transform.
    """
    campaign, towers, creeps = content
    ordered = list(tiers.values())
    runs = {}
    for tier in (ordered[0], ordered[-1]):
        scaled, scaled_creeps = tier.apply(campaign, creeps)
        runs[tier.id] = play(scaled, towers, scaled_creeps, autoplay.Reference(0), 0)
    return runs


def test_the_reference_bot_clears_the_hardest_difficulty(outer_tier_runs, tiers) -> None:
    """The floor, on the tier where it is a real constraint.

    A difficulty nothing can be proven to finish is not a difficulty, it is
    untested content -- and this requirement is what caps how hard Hard is
    allowed to be. If it fails, soften the multipliers rather than deleting the
    test.
    """
    hardest = list(tiers.values())[-1].id
    run = outer_tier_runs[hardest]
    assert run.outcome is RunOutcome.WON, (
        f"{hardest} fell over on stage {run.map_number} "
        f"({run.world.level.name}) wave {run.world.wave_number}"
    )


def test_the_reference_bot_clears_the_easiest_difficulty(outer_tier_runs, tiers) -> None:
    easiest = list(tiers.values())[0].id
    assert outer_tier_runs[easiest].outcome is RunOutcome.WON


def test_the_difficulties_are_ordered(outer_tier_runs, reference_runs, tiers) -> None:
    """The failure no per-tier check can see.

    Three tiers can each sit comfortably inside their own brackets while Hard is
    easier than Normal. Measured on what the reference bot has left at the end,
    which is the one number that means the same thing on all three.
    """
    ordered = list(tiers.values())
    easiest, hardest = ordered[0].id, ordered[-1].id
    # Seed 0 throughout. Comparing one tier's seed 0 against another's best of
    # two would measure the seeds rather than the tiers.
    finishes = [
        outer_tier_runs[easiest].lives,
        reference_runs[0].lives,
        outer_tier_runs[hardest].lives,
    ]
    assert finishes[0] > finishes[1] > finishes[2], (
        f"{[t.name for t in ordered]} finish on {finishes} -- not ordered"
    )


def test_a_wall_of_arrows_still_fails_the_hardest_difficulty(content, tiers) -> None:
    """The ceiling holds where it is supposed to.

    Deliberately not asserted on the easiest tier: a bad build surviving is what
    an easy difficulty *is*, and `tools/balance.py` reports the greedy bot
    clearing it rather than failing on it.
    """
    campaign, towers, creeps = content
    hardest = list(tiers.values())[-1]
    scaled, scaled_creeps = hardest.apply(campaign, creeps)
    run = play(scaled, towers, scaled_creeps, autoplay.Greedy(), 0)
    assert run.outcome is RunOutcome.LOST


# --- the sanity check --------------------------------------------------------
def test_building_nothing_loses_almost_immediately(content) -> None:
    """Guards the suite from passing on a game with no enemies in it."""
    campaign, towers, creeps = content
    run = play(campaign, towers, creeps, autoplay.Idle(), 0)
    assert run.outcome is RunOutcome.LOST
    assert run.map_number == 1
    assert run.total_ticks < 90 * config.TICKS_PER_SEC
