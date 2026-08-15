"""The difficulty transform.

A difficulty is arithmetic on frozen content, so nearly all of it can be checked
without simulating a tick -- which is the point of building it as a transform
rather than as a flag the sim reads. The two claims that actually need whole
campaigns played (the reference bot clears Hard, the tiers are ordered) live in
`test_playthrough.py` and `tools/balance.py`; everything else is here and runs
in milliseconds.
"""

from __future__ import annotations

import pytest

from tower_defense_core import config
from tower_defense_core.core import campaign_io
from tower_defense_core.core.campaign import Campaign
from tower_defense_core.core.level import Level, Wave, WaveSpec
from tower_defense_core.game.creeps import load_creeps
from tower_defense_core.game.difficulty import (
    DEFAULT_ID,
    Difficulty,
    load_difficulties,
    pick,
)
from tower_defense_core.game.towers import load_towers

ROWS = (
    "########",
    "S,,,,,,X",
    "#.T..T.#",
    "########",
)


def make_level(name: str = "Test", gold: int = 200, lives: int = 20) -> Level:
    return Level(
        name=name,
        rows=ROWS,
        waves=(
            Wave(groups=(WaveSpec("grunt", 8, 30),), bounty=10),
            Wave(groups=(WaveSpec("grunt", 4, 30), WaveSpec("brute", 2, 60, 90)), bounty=20),
        ),
        starting_gold=gold,
        starting_lives=lives,
    )


def make_difficulty(**overrides) -> Difficulty:
    base = dict(
        id="test",
        name="Test",
        blurb="",
        starting_lives=20,
        heal_per_map=1,
    )
    base.update(overrides)
    return Difficulty(**base)


@pytest.fixture(scope="module")
def difficulties() -> dict[str, Difficulty]:
    return load_difficulties(config.DIFFICULTY_DATA)


@pytest.fixture(scope="module")
def shipped():
    if not (config.LEVELS_DIR / "campaign.json").exists():
        pytest.skip("no maps built yet -- run `python tools/make_level.py`")
    campaign = campaign_io.load(config.LEVELS_DIR / "campaign.json")
    return campaign, load_towers(config.TOWERS_DATA), load_creeps(config.CREEPS_DATA)


# --- the shipped file ---------------------------------------------------------
def test_three_difficulties_ship(difficulties) -> None:
    assert list(difficulties) == ["easy", "normal", "hard"]


def test_the_default_is_one_of_them(difficulties) -> None:
    assert DEFAULT_ID in difficulties
    assert pick(difficulties).id == DEFAULT_ID
    assert pick(difficulties, "hard").id == "hard"
    assert pick(difficulties, "nonsense").id == DEFAULT_ID


def test_file_order_is_difficulty_order(difficulties) -> None:
    """File order is menu order, and the menu reads easiest-first.

    Checked against the numbers rather than the labels: three tiers named Easy,
    Normal and Hard that are not actually ordered is the exact failure the
    labels cannot show you.
    """
    tiers = list(difficulties.values())
    assert [t.starting_lives for t in tiers] == sorted(
        (t.starting_lives for t in tiers), reverse=True
    )
    assert [t.heal_per_map for t in tiers] == sorted(
        (t.heal_per_map for t in tiers), reverse=True
    )
    assert [t.creep_hp for t in tiers] == sorted(t.creep_hp for t in tiers)
    assert [t.creep_count for t in tiers] == sorted(t.creep_count for t in tiers)
    assert [t.gold for t in tiers] == sorted((t.gold for t in tiers), reverse=True)


# --- normal is the identity ---------------------------------------------------
def test_normal_is_exactly_the_shipped_game(difficulties, shipped) -> None:
    """The claim the whole design rests on.

    If Normal is not the identity then every balance number in the README was
    measured against a game nobody can now play, and the difficulty layer has
    silently become a fourth difficulty. Equality rather than a spot-check on a
    field or two, because it is free: `Campaign`, `Level` and `CreepType` are
    all frozen dataclasses over tuples.
    """
    campaign, _towers, creeps = shipped
    scaled_campaign, scaled_creeps = difficulties["normal"].apply(campaign, creeps)
    assert scaled_campaign == campaign
    assert scaled_creeps == creeps


def test_normal_agrees_with_the_generator_about_lives_and_heal(
    difficulties, shipped
) -> None:
    """Names the drift the identity test would otherwise report as a wall of diff.

    `starting_lives` and `heal_per_map` are written in two places -- the
    generator and `difficulty.json` -- and nothing links them but this.
    """
    campaign, _towers, _creeps = shipped
    normal = difficulties["normal"]
    assert normal.heal_per_map == campaign.heal_per_map
    assert normal.starting_lives == campaign.maps[0].starting_lives


# --- the transform ------------------------------------------------------------
def test_it_scales_the_things_it_says_it_scales() -> None:
    tier = make_difficulty(
        starting_lives=12, heal_per_map=0, creep_hp=1.25, creep_count=1.2, gold=0.9
    )
    campaign = Campaign(maps=(make_level(gold=200),), heal_per_map=3)
    creeps = load_creeps(config.CREEPS_DATA)

    scaled, scaled_creeps = tier.apply(campaign, creeps)
    level = scaled.maps[0]

    assert scaled.heal_per_map == 0
    assert level.starting_lives == 12
    assert level.starting_gold == 180
    assert level.waves[0].groups[0].count == 10  # 8 x 1.2
    assert level.waves[0].bounty == 9  # 10 x 0.9
    assert scaled_creeps["grunt"].hp == round(creeps["grunt"].hp * 1.25)


def test_it_leaves_alone_the_things_it_says_it_leaves_alone() -> None:
    """Armour, speed and kill bounty are what a creep *is*.

    Scaling armour would change which tower answers a brute rather than how hard
    the brute is -- a different game per difficulty, not a difficulty. Spacing
    and lead-in stay put for the same reason: a wave's shape is authored.
    """
    tier = make_difficulty(creep_hp=1.5, creep_count=1.5, gold=0.5)
    creeps = load_creeps(config.CREEPS_DATA)
    campaign = Campaign(maps=(make_level(),))

    scaled, scaled_creeps = tier.apply(campaign, creeps)

    for key, creep in creeps.items():
        after = scaled_creeps[key]
        assert (after.armour, after.speed, after.bounty) == (
            creep.armour,
            creep.speed,
            creep.bounty,
        )
        assert after.leak_cost == creep.leak_cost

    original = campaign.maps[0].waves[1].groups[1]
    after = scaled.maps[0].waves[1].groups[1]
    assert (after.spacing, after.lead_in) == (original.spacing, original.lead_in)
    assert scaled.maps[0].rows == campaign.maps[0].rows


def test_nothing_is_ever_scaled_out_of_existence() -> None:
    """A group of zero creeps makes `Level.problems()` complain about content
    that is fine. The floor is in `_scaled` so no caller has to remember it."""
    tier = make_difficulty(creep_hp=0.01, creep_count=0.01, gold=0.01)
    campaign = Campaign(maps=(make_level(gold=1),))
    creeps = load_creeps(config.CREEPS_DATA)

    scaled, scaled_creeps = tier.apply(campaign, creeps)

    assert scaled.problems() == []
    for wave in scaled.maps[0].waves:
        for group in wave.groups:
            assert group.count >= 1
    assert all(creep.hp >= 1 for creep in scaled_creeps.values())
    assert scaled.maps[0].starting_gold >= 1


def test_applying_a_difficulty_does_not_touch_the_original() -> None:
    """The menu keeps the only untransformed copy, and hands it out repeatedly.

    A transform that mutated its input would turn switching from Hard to Easy on
    the title screen into a fourth difficulty nobody designed.
    """
    campaign = Campaign(maps=(make_level(gold=200, lives=20),), heal_per_map=3)
    creeps = load_creeps(config.CREEPS_DATA)
    before_gold = campaign.maps[0].starting_gold
    before_hp = creeps["grunt"].hp

    hard = make_difficulty(starting_lives=12, heal_per_map=0, creep_hp=2.0, gold=0.5)
    hard.apply(campaign, creeps)

    assert campaign.maps[0].starting_gold == before_gold
    assert campaign.heal_per_map == 3
    assert creeps["grunt"].hp == before_hp


def test_transforms_do_not_compound(difficulties) -> None:
    """Easy over Hard is not Easy, and must never be reachable.

    Guarded structurally -- `MenuScene` owns the only untransformed copy -- but
    the arithmetic is worth pinning too, because the symptom of getting it wrong
    is a difficulty that is subtly off rather than an error.
    """
    campaign = Campaign(maps=(make_level(gold=200),), heal_per_map=3)
    creeps = load_creeps(config.CREEPS_DATA)

    once = difficulties["easy"].apply(campaign, creeps)
    twice = difficulties["easy"].apply(*difficulties["hard"].apply(campaign, creeps))

    assert once != twice


# --- every tier is playable ---------------------------------------------------
@pytest.mark.parametrize("tier_id", ("easy", "normal", "hard"))
def test_every_difficulty_is_playable_on_the_shipped_campaign(
    difficulties, shipped, tier_id: str
) -> None:
    """Including the opening purse, which is the check this can actually fail.

    Hard multiplies a stage's gold by 0.9, and stage one clears the floor of
    "the dearest tower plus two of the cheapest" by twelve gold. One edit to
    that multiplier makes every stage unaffordable on arrival, for a reason that
    would read from the inside as the stages being too hard.
    """
    campaign, towers, _creeps = shipped
    assert difficulties[tier_id].problems(campaign, towers) == []


def test_a_purse_multiplier_that_goes_too_far_is_refused(difficulties, shipped) -> None:
    """The guard above is only worth having if it can fail. This proves it does."""
    campaign, towers, _creeps = shipped
    broke = make_difficulty(id="broke", name="Broke", gold=0.2)
    problems = broke.problems(campaign, towers)
    assert problems
    assert "cannot" in problems[0]
