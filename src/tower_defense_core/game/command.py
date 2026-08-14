"""What the player wants to do this tick.

The seam between "someone clicked a plot" and "the world changed". The sim takes
`Command` objects and nothing else -- it never sees a mouse, a keyboard, or a
build palette. Two things fall out of that:

* a test scripts an entire defense by handing over a list of Commands, no input
  layer needed;
* `tools/balance.py`'s builder bot goes through exactly the code path a player
  does, so it cannot accidentally build something a player could not.

A Command is a *request*. The sim decides whether it is legal, and refuses with
a reason the HUD can show -- see `economy.py`.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class CommandKind(str, Enum):
    NOTHING = "nothing"
    BUILD = "build"
    SELL = "sell"
    UPGRADE = "upgrade"
    SET_POLICY = "set_policy"
    #: Release the next wave now rather than waiting out the timer. The only
    #: command with a *reward* attached -- see `world.early_bonus`.
    START_WAVE = "start_wave"


@dataclass(frozen=True)
class Command:
    """One request, or none. At most one is processed per tick.

    One per tick rather than a queue on purpose: a player cannot click twice in
    a sixtieth of a second, and allowing a batch would let the balance bot do
    things with the economy that no hand could -- selling and rebuilding the
    whole board between two creeps, for one.
    """

    kind: CommandKind = CommandKind.NOTHING
    #: Which plot. Required by BUILD, SELL, UPGRADE and SET_POLICY.
    tile: tuple[int, int] | None = None
    #: Which tower type to place. BUILD only.
    tower_id: str = ""
    #: SET_POLICY only. See `targeting.POLICIES`.
    policy: str = ""
    #: Which of `towers.TRACKS` to buy a level on. UPGRADE only, and empty means
    #: "the cheapest one available" -- what clicking a tower does.
    track: str = ""

    @property
    def is_nothing(self) -> bool:
        return self.kind is CommandKind.NOTHING


NOTHING = Command()


def build(tile: tuple[int, int], tower_id: str) -> Command:
    return Command(kind=CommandKind.BUILD, tile=tile, tower_id=tower_id)


def sell(tile: tuple[int, int]) -> Command:
    return Command(kind=CommandKind.SELL, tile=tile)


def upgrade(tile: tuple[int, int], track: str = "") -> Command:
    """Buy a level. No track named means the cheapest one still available."""
    return Command(kind=CommandKind.UPGRADE, tile=tile, track=track)


def set_policy(tile: tuple[int, int], policy: str) -> Command:
    return Command(kind=CommandKind.SET_POLICY, tile=tile, policy=policy)


def start_wave() -> Command:
    return Command(kind=CommandKind.START_WAVE)
