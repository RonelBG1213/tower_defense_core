"""The feel pass: damage numbers, screenshake, muzzle flashes, hit sparks.

**Nothing here can change whether a wave leaks.** Every effect is fed by events
the sim emitted and never read back, and every effect counts down on the
renderer's own clock rather than on the sim's. `tests/test_effects.py` plays the
same seeded map with effects on and off and demands the two come out identical.

That constraint is why this module owns its own list of particles rather than
hanging state off creeps and towers: a field on a Creep is a field the sim could
one day branch on by accident, and this way it physically cannot.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

from .. import config
from ..core.vec2 import Vec2, from_angle
from ..game.events import Event, EventKind


@dataclass
class FloatingNumber:
    """A damage or gold number drifting upward and fading."""

    text: str
    pos: Vec2
    color: tuple[int, int, int]
    ticks_left: int
    rise: float = 0.35


@dataclass
class Spark:
    pos: Vec2
    velocity: Vec2
    color: tuple[int, int, int]
    ticks_left: int


#: How long a damage number lingers. Long enough to read at a glance, short
#: enough that a swarm wave does not become a wall of text over the path.
NUMBER_TICKS = 34
GOLD_TICKS = 46


class Effects:
    """Everything cosmetic, driven by the sim's event stream."""

    def __init__(self, enabled: bool = True, seed: int = 0) -> None:
        #: The switch `test_effects.py` flips. With it off nothing is spawned
        #: and nothing is drawn, and the map must still play out identically.
        self.enabled = enabled
        #: Its own rng, separate from the world's. Sharing the world's would let
        #: turning effects off change the sim's random stream -- exactly the
        #: coupling this module exists to avoid.
        self.rng = random.Random(seed)

        self.numbers: list[FloatingNumber] = []
        self.sparks: list[Spark] = []
        self.shake_ticks = 0
        self.shake_strength = 0

    # --- taking events in ----------------------------------------------------
    def absorb(self, events: list[Event]) -> None:
        if not self.enabled:
            return
        for event in events:
            self._absorb_one(event)

    def _absorb_one(self, event: Event) -> None:
        match event.kind:
            case EventKind.HIT:
                self.numbers.append(
                    FloatingNumber(str(event.amount), event.pos, config.WHITE, NUMBER_TICKS)
                )
                self._burst(event.pos, config.WHITE, count=3)
            case EventKind.KILL:
                self.numbers.append(
                    FloatingNumber(
                        f"+{event.amount}", event.pos, config.GOLD, GOLD_TICKS, rise=0.28
                    )
                )
                self._burst(event.pos, config.GOLD, count=7)
            case EventKind.LEAK:
                self.numbers.append(
                    FloatingNumber(f"-{event.amount}", event.pos, config.BAD, GOLD_TICKS)
                )
                self.shake(8, strength=2)
            case EventKind.SHOOT:
                self._burst(event.pos, config.ACCENT, count=2, speed=0.6)
            case EventKind.SHIELD_UP:
                self._burst(event.pos, config.FROST, count=10, speed=1.2)
            case EventKind.BUILD | EventKind.UPGRADE:
                self.numbers.append(
                    FloatingNumber(f"-{event.amount}", event.pos, config.GOLD, GOLD_TICKS)
                )
            case EventKind.SELL:
                self.numbers.append(
                    FloatingNumber(f"+{event.amount}", event.pos, config.GOOD, GOLD_TICKS)
                )
            case EventKind.MAP_LOST:
                self.shake(20, strength=3)

    def _burst(
        self,
        pos: Vec2,
        color: tuple[int, int, int],
        count: int,
        speed: float = 1.1,
    ) -> None:
        for _ in range(count):
            angle = self.rng.uniform(0.0, math.tau)
            self.sparks.append(
                Spark(
                    pos=pos,
                    velocity=from_angle(angle, self.rng.uniform(0.3, speed)),
                    color=color,
                    ticks_left=self.rng.randint(8, 18),
                )
            )

    def shake(self, ticks: int, strength: int) -> None:
        if not self.enabled:
            return
        # Takes the strongest pending shake rather than adding: two leaks in one
        # tick should not throw the board off the screen.
        self.shake_ticks = max(self.shake_ticks, ticks)
        self.shake_strength = max(self.shake_strength, strength)

    # --- its own clock -------------------------------------------------------
    def update(self) -> None:
        """One tick of decay. Called from the scene, not from the sim."""
        if not self.enabled:
            return

        alive_numbers = []
        for number in self.numbers:
            number.ticks_left -= 1
            number.pos = Vec2(number.pos.x, number.pos.y - number.rise)
            if number.ticks_left > 0:
                alive_numbers.append(number)
        self.numbers = alive_numbers

        alive_sparks = []
        for spark in self.sparks:
            spark.ticks_left -= 1
            spark.pos = spark.pos + spark.velocity
            spark.velocity = spark.velocity * 0.88
            if spark.ticks_left > 0:
                alive_sparks.append(spark)
        self.sparks = alive_sparks

        if self.shake_ticks > 0:
            self.shake_ticks -= 1
            if self.shake_ticks == 0:
                self.shake_strength = 0

    def shake_offset(self) -> tuple[int, int]:
        if not self.enabled or self.shake_ticks <= 0 or self.shake_strength <= 0:
            return (0, 0)
        reach = self.shake_strength
        return (self.rng.randint(-reach, reach), self.rng.randint(-reach, reach))

    def clear(self) -> None:
        """Drop everything. Called at a map boundary so numbers from the map
        just cleared do not drift over the one just started."""
        self.numbers.clear()
        self.sparks.clear()
        self.shake_ticks = 0
        self.shake_strength = 0
