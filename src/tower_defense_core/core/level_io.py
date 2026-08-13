"""Reading and writing `levels/*.json`.

Carries a `schema_version` from the first file written. Adding it later means
guessing at the shape of files already on disk; adding it now costs one integer
and makes every future format change a migration instead of a break.

The route is *not* stored. It is traced from `rows` every time the map is loaded
(`core/path.py`), so the picture and the path a creep walks cannot drift apart.
Writing the waypoints alongside the picture would be faster to load and would
eventually be a lie.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .level import Level, Wave, WaveSpec

SCHEMA_VERSION = 1


class LevelFormatError(ValueError):
    """A map file that cannot be turned into a Level at all.

    Distinct from `Level.problems()`, which is about a map that parses fine but
    would not be fair to play -- a branching path is a design mistake, a missing
    `rows` key is a broken file.
    """


def to_dict(level: Level) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "name": level.name,
        "tile": level.tile,
        "starting_gold": level.starting_gold,
        "starting_lives": level.starting_lives,
        "rows": list(level.rows),
        "waves": [
            {
                "bounty": wave.bounty,
                "groups": [
                    {
                        "creep": group.creep_id,
                        "count": group.count,
                        "spacing": group.spacing,
                        "lead_in": group.lead_in,
                    }
                    for group in wave.groups
                ],
            }
            for wave in level.waves
        ],
    }


def from_dict(payload: dict[str, Any]) -> Level:
    version = payload.get("schema_version", SCHEMA_VERSION)
    if version > SCHEMA_VERSION:
        raise LevelFormatError(
            f"map was written by a newer build (schema {version}, this build reads "
            f"{SCHEMA_VERSION})"
        )

    rows = payload.get("rows")
    if not isinstance(rows, list) or not rows or not all(isinstance(r, str) for r in rows):
        raise LevelFormatError("'rows' must be a non-empty list of strings")

    try:
        waves = tuple(_wave_from_dict(entry) for entry in payload.get("waves", []))
    except (KeyError, TypeError, ValueError) as exc:
        raise LevelFormatError(f"a wave entry is malformed: {exc}") from exc

    return Level(
        name=payload.get("name", "unnamed"),
        rows=tuple(rows),
        waves=waves,
        starting_gold=int(payload.get("starting_gold", 60)),
        starting_lives=int(payload.get("starting_lives", 20)),
        tile=int(payload.get("tile", 16)),
    )


def _wave_from_dict(payload: dict[str, Any]) -> Wave:
    groups = payload.get("groups")
    if not isinstance(groups, list):
        raise ValueError("a wave needs a 'groups' list")
    return Wave(
        groups=tuple(
            WaveSpec(
                creep_id=str(group["creep"]),
                count=int(group["count"]),
                spacing=int(group["spacing"]),
                lead_in=int(group.get("lead_in", 0)),
            )
            for group in groups
        ),
        bounty=int(payload.get("bounty", 0)),
    )


def load(path: Path) -> Level:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise LevelFormatError(f"{path.name} is not valid JSON: {exc}") from exc
    return from_dict(payload)


def save(level: Level, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(to_dict(level), indent=2) + "\n", encoding="utf-8")
