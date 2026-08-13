"""What happened this tick, for the presentation layer to react to.

**The sim emits these and never reads them back.** That one rule is what makes
the feel pass -- screenshake, damage numbers, muzzle flashes, the little arc a
shell draws -- unable to change whether a wave leaks. `tests/test_effects.py`
runs the same seeded map with effects on and off and demands the two come out
identical, and this is the property that makes that test passable.

The list is cleared at the top of every step, so an uncollected event is lost
rather than leaked. A renderer that forgets to drain simply misses a frame of
sparkle; it does not grow a list for the length of the game.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from ..core.vec2 import ZERO, Vec2


class EventKind(str, Enum):
    #: A tower fired. `source_id` is the tower.
    SHOOT = "shoot"
    #: Damage landed on a creep. `amount` is what actually got through armour
    #: and shields, not what was rolled -- a damage number showing the raw value
    #: would tell the player their tesla is working when it is not.
    HIT = "hit"
    #: A creep died. `amount` is the bounty paid.
    KILL = "kill"
    #: A creep reached the goal. `amount` is lives lost.
    LEAK = "leak"
    #: A shot expired or detonated on nothing.
    SHOT_SPENT = "shot_spent"
    #: A tower was placed, upgraded or sold. `amount` is the gold moved.
    BUILD = "build"
    UPGRADE = "upgrade"
    SELL = "sell"
    #: A command was refused. `reason` says why, and the HUD shows it -- a
    #: refusal the player cannot see reads as an unresponsive game.
    REFUSED = "refused"
    WAVE_START = "wave_start"
    WAVE_CLEAR = "wave_clear"
    #: The boss put its shield up or dropped it.
    SHIELD_UP = "shield_up"
    SHIELD_DOWN = "shield_down"
    MAP_WON = "map_won"
    MAP_LOST = "map_lost"


@dataclass(frozen=True)
class Event:
    kind: EventKind
    pos: Vec2 = ZERO
    #: Whoever caused it -- a tower id for SHOOT, a creep id for KILL.
    source_id: int = -1
    #: Whatever the kind says it is: damage, gold, lives, a wave number.
    amount: int = 0
    #: Human-readable, and only ever for the player's benefit. Nothing branches
    #: on this string.
    reason: str = ""
