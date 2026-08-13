"""The save format. The one property that matters is that a round trip is exact."""

from __future__ import annotations

import json

import pytest

from tower_defense_core.core.level import Level, Wave, WaveSpec
from tower_defense_core.core import level_io

LEVEL = Level(
    name="Test Bend",
    rows=(
        "#######",
        "#.T.T.#",
        "S,,,,,X",
        "#.T...#",
        "#######",
    ),
    waves=(
        Wave(groups=(WaveSpec("grunt", 4, 40),), bounty=12),
        Wave(
            groups=(WaveSpec("runner", 6, 22), WaveSpec("brute", 2, 70, lead_in=120)),
            bounty=18,
        ),
    ),
    starting_gold=75,
    starting_lives=18,
)


def test_round_trip_is_exact() -> None:
    # load(save(x)) == x. Anything less and the format is quietly untrustworthy:
    # a map plays differently after being written back out.
    assert level_io.from_dict(level_io.to_dict(LEVEL)) == LEVEL


def test_round_trip_through_a_file(tmp_path) -> None:
    path = tmp_path / "map1.json"
    level_io.save(LEVEL, path)
    assert level_io.load(path) == LEVEL


def test_the_route_is_not_stored(tmp_path) -> None:
    # Deriving it from `rows` on every load is what stops the picture and the
    # path a creep walks from drifting apart.
    path = tmp_path / "map1.json"
    level_io.save(LEVEL, path)
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert "waypoints" not in payload
    assert "route" not in payload


def test_a_schema_version_is_written() -> None:
    assert level_io.to_dict(LEVEL)["schema_version"] == level_io.SCHEMA_VERSION


def test_a_newer_schema_is_refused_rather_than_guessed_at() -> None:
    payload = level_io.to_dict(LEVEL)
    payload["schema_version"] = level_io.SCHEMA_VERSION + 1
    with pytest.raises(level_io.LevelFormatError, match="newer build"):
        level_io.from_dict(payload)


def test_missing_rows_is_a_broken_file_not_an_unfair_map() -> None:
    # LevelFormatError is for a file that cannot become a Level at all;
    # Level.problems() is for one that parses but would not be fair to play.
    with pytest.raises(level_io.LevelFormatError, match="'rows'"):
        level_io.from_dict({"name": "x", "waves": []})


def test_a_malformed_wave_is_reported_as_such() -> None:
    payload = level_io.to_dict(LEVEL)
    del payload["waves"][0]["groups"][0]["count"]
    with pytest.raises(level_io.LevelFormatError, match="wave entry is malformed"):
        level_io.from_dict(payload)


def test_bad_json_names_the_file(tmp_path) -> None:
    path = tmp_path / "map1.json"
    path.write_text("{ this is not json", encoding="utf-8")
    with pytest.raises(level_io.LevelFormatError, match="map1.json is not valid JSON"):
        level_io.load(path)


def test_defaults_fill_in_for_an_older_minimal_file() -> None:
    level = level_io.from_dict({"rows": ["S,X"], "waves": []})
    assert level.tile == 16
    assert level.starting_gold == 60
    assert level.starting_lives == 20
