"""Reading `levels/campaign.json`.

The campaign file is a running order and nothing else -- a list of map filenames
plus the between-map heal. Keeping the maps in their own files means a map can be
played standalone (`--map 3`) and regenerated on its own, and it keeps a diff to
one map when only one changed.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .campaign import Campaign
from .level_io import LevelFormatError, load as load_level

SCHEMA_VERSION = 1


class CampaignFormatError(ValueError):
    """A campaign file that cannot be turned into a Campaign at all."""


def load(path: Path) -> Campaign:
    try:
        payload: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise CampaignFormatError(
            f"{path} does not exist -- run `python tools/make_level.py` to build the maps"
        ) from exc
    except json.JSONDecodeError as exc:
        raise CampaignFormatError(f"{path.name} is not valid JSON: {exc}") from exc

    version = payload.get("schema_version", SCHEMA_VERSION)
    if version > SCHEMA_VERSION:
        raise CampaignFormatError(
            f"campaign was written by a newer build (schema {version}, this build "
            f"reads {SCHEMA_VERSION})"
        )

    names = payload.get("maps")
    if not isinstance(names, list) or not names:
        raise CampaignFormatError("'maps' must be a non-empty list of filenames")

    maps = []
    for name in names:
        map_path = path.parent / str(name)
        try:
            maps.append(load_level(map_path))
        except FileNotFoundError as exc:
            raise CampaignFormatError(
                f"the campaign lists '{name}', which is not in {path.parent}"
            ) from exc
        except LevelFormatError as exc:
            raise CampaignFormatError(f"{name}: {exc}") from exc

    return Campaign(maps=tuple(maps), heal_per_map=int(payload.get("heal_per_map", 3)))


def save(campaign: Campaign, path: Path, filenames: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": SCHEMA_VERSION,
        "heal_per_map": campaign.heal_per_map,
        "maps": filenames,
    }
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
