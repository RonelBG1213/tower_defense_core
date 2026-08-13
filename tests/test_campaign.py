"""The run of maps, and the carry-over rule that makes it one arc."""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

from tower_defense_core.core.campaign import Campaign
from tower_defense_core.core import campaign_io, level_io
from tower_defense_core.core.level import Level, Wave, WaveSpec


def make_level(name: str, lives: int = 20) -> Level:
    return Level(
        name=name,
        rows=("#####", "#.T.#", "S,,,X", "#####"),
        waves=(Wave(groups=(WaveSpec("grunt", 4, 40),), bounty=10),),
        starting_lives=lives,
    )


def make_campaign(count: int = 3, **kwargs) -> Campaign:
    return Campaign(maps=tuple(make_level(f"map{i}") for i in range(count)), **kwargs)


def test_a_good_campaign_has_no_problems() -> None:
    assert make_campaign().problems() == []
    assert make_campaign().is_playable


def test_problems_name_the_map_they_came_from() -> None:
    # So a broken map four is findable without opening four files.
    broken = replace(make_level("Broken"), rows=("#####", "S,.,X", "#####"))
    campaign = Campaign(maps=(make_level("Fine"), broken))

    issues = campaign.problems()
    assert issues
    assert all(issue.startswith("map 2 (Broken):") for issue in issues)


def test_an_empty_campaign_is_refused() -> None:
    assert Campaign(maps=()).problems() == ["the campaign has no maps in it"]


def test_starting_lives_come_from_the_first_map() -> None:
    campaign = Campaign(maps=(make_level("a", lives=15), make_level("b", lives=99)))
    assert campaign.starting_lives == 15


def test_clearing_a_map_refunds_lives() -> None:
    campaign = make_campaign(count=3, heal_per_map=3)
    assert campaign.lives_after_clearing(0, lives=12) == 15


def test_the_refund_never_exceeds_what_the_campaign_issued() -> None:
    # A refund, not a way to bank more margin than the game was balanced to give.
    campaign = make_campaign(count=3, heal_per_map=5)
    assert campaign.lives_after_clearing(0, lives=19) == 20
    assert campaign.lives_after_clearing(0, lives=20) == 20


def test_the_last_map_pays_no_refund() -> None:
    # Nothing follows it, so a heal there would only inflate the final score.
    campaign = make_campaign(count=3, heal_per_map=3)
    assert campaign.lives_after_clearing(2, lives=8) == 8


def test_damage_carries_between_maps() -> None:
    # The whole progression system: clearing a map badly still costs you at the
    # boss, but does not end the run.
    campaign = make_campaign(count=4, heal_per_map=3)
    lives = campaign.starting_lives
    for index in range(3):
        lives -= 6  # a rough map
        lives = campaign.lives_after_clearing(index, lives)
    assert lives == 20 - 18 + 9


# --- the file format ---------------------------------------------------------
def write_campaign(tmp_path, count: int = 2, heal: int = 3) -> None:
    names = []
    for index in range(count):
        name = f"map{index + 1}.json"
        level_io.save(make_level(f"Map {index + 1}"), tmp_path / name)
        names.append(name)
    (tmp_path / "campaign.json").write_text(
        json.dumps({"schema_version": 1, "heal_per_map": heal, "maps": names}),
        encoding="utf-8",
    )


def test_loads_a_campaign_and_its_maps(tmp_path) -> None:
    write_campaign(tmp_path, count=3, heal=4)
    campaign = campaign_io.load(tmp_path / "campaign.json")
    assert len(campaign) == 3
    assert campaign.heal_per_map == 4
    assert campaign[0].name == "Map 1"


def test_a_missing_campaign_file_says_how_to_build_one(tmp_path) -> None:
    with pytest.raises(campaign_io.CampaignFormatError, match="make_level.py"):
        campaign_io.load(tmp_path / "nothing.json")


def test_a_campaign_listing_a_missing_map_names_it(tmp_path) -> None:
    (tmp_path / "campaign.json").write_text(
        json.dumps({"maps": ["ghost.json"]}), encoding="utf-8"
    )
    with pytest.raises(campaign_io.CampaignFormatError, match="ghost.json"):
        campaign_io.load(tmp_path / "campaign.json")


def test_round_trip_through_files(tmp_path) -> None:
    write_campaign(tmp_path, count=2)
    loaded = campaign_io.load(tmp_path / "campaign.json")
    campaign_io.save(loaded, tmp_path / "again.json", ["map1.json", "map2.json"])
    assert campaign_io.load(tmp_path / "again.json") == loaded
