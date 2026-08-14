"""Gold, lives, and whether a command is allowed.

Every legality check returns **a reason for refusing, or None for "go ahead"**.
Strings rather than booleans, and a string rather than an exception, because
every one of these refusals is a thing the player did and needs told about: a
build that silently does nothing reads as a broken game, and one that raises
takes the whole frame down over a misclick.

Nothing here mutates anything. These are questions; `sim.py` asks them and then
acts. Keeping them pure is what lets the balance bot ask "could I afford this?"
without a speculative build-and-undo.
"""

from __future__ import annotations

from ..core.level import Level
from .targeting import POLICIES
from .towers import TRACK_LABELS, TRACKS, Tower, TowerType


def check_build(
    level: Level,
    towers_by_tile: dict[tuple[int, int], Tower],
    gold: int,
    tile: tuple[int, int],
    tower_type: TowerType | None,
    tower_id: str = "",
) -> str | None:
    if tower_type is None:
        return f"there is no such tower as '{tower_id}'"
    if not level.is_plot(*tile):
        # Covers path, grass, rock and off-map in one message, because from the
        # player's side they are all "not there".
        return "you can only build on a plot"
    if tile in towers_by_tile:
        return "that plot is taken"
    if gold < tower_type.build_cost:
        return f"{tower_type.name} costs {tower_type.build_cost}; you have {gold}"
    return None


def check_upgrade(tower: Tower | None, gold: int, track: str = "") -> str | None:
    """Whether one level on `track` may be bought.

    An empty track only reaches here when the caller could not resolve one,
    which means the tower has nothing left to buy on any of them -- so the
    refusal says that rather than complaining about a missing argument.
    """
    if tower is None:
        return "there is no tower there"
    if not track:
        return f"{tower.type.name} is fully upgraded"
    if track not in TRACKS:
        return f"'{track}' is not an upgrade track"
    if tower.type.levels_on(track) == 0:
        return f"{tower.type.name} has no {TRACK_LABELS[track]} upgrades"
    if not tower.can_upgrade(track):
        return f"its {TRACK_LABELS[track]} is already maxed"
    cost = tower.upgrade_cost(track)
    assert cost is not None  # can_upgrade just proved it
    if gold < cost:
        return f"that upgrade costs {cost}; you have {gold}"
    return None


def check_sell(tower: Tower | None) -> str | None:
    if tower is None:
        return "there is no tower there"
    return None


def check_policy(tower: Tower | None, policy: str) -> str | None:
    if tower is None:
        return "there is no tower there"
    if policy not in POLICIES:
        return f"'{policy}' is not a targeting policy"
    return None


def check_start_wave(wave_index: int, total_waves: int, wave_running: bool) -> str | None:
    if wave_running:
        return "a wave is already in progress"
    if wave_index >= total_waves:
        return "there are no waves left"
    return None


def early_bonus(ticks_early: int, per_second: int = 1, cap: int = 25) -> int:
    """Gold for calling a wave in before its timer runs out.

    The point is to make the gap between waves a *decision* rather than dead
    time: bank the interest and build another tower, or take the gold and fight
    with what you have. Capped so a player who leaves the first map fully built
    and then calls eight waves back to back cannot buy the rest of the campaign
    with saved seconds.
    """
    if ticks_early <= 0:
        return 0
    return min(cap, (ticks_early // 60) * per_second)
