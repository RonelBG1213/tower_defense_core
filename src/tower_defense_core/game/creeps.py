"""What walks the path, and what it is currently suffering.

Two kinds of thing live here, and keeping them apart matters:

* **`CreepType`** is immutable content, loaded from `data/creeps.json`. Tuning
  the game means editing that file, never this one.
* **`Creep`** is live state -- how far along it is, what it has left, how long
  the ice has left to bite and how much poison is still in it. One per thing on
  the board, mutated in place by the sim.

Every duration is in simulation ticks and speed is pixels per tick *along the
route*, not through space. A creep has no velocity vector and no facing it
chose: it has one float, `distance`, and the route decides where that puts it.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from ..core.vec2 import ZERO, Vec2


# --- content -----------------------------------------------------------------
@dataclass(frozen=True)
class CreepType:
    id: str
    name: str
    sprite: str
    hp: int
    #: Pixels of route covered per tick, before any slow.
    speed: float
    #: Flat damage reduction, applied per hit, with a floor of 1 damage getting
    #: through. Flat rather than a percentage on purpose: it is what makes a
    #: rapid-fire tower of small hits fail against a brute while one big hit
    #: still lands, so armour changes *which* tower you want rather than just
    #: how many.
    armour: int = 0
    #: Gold paid for killing it.
    bounty: int = 2
    #: Lives lost if it reaches the goal. More than one is how a boss leaking
    #: ends a run rather than denting it.
    leak_cost: int = 1
    #: Hit radius, in pixels. Also what splash tests against.
    radius: float = 5.0
    #: Whole-number upscale for the sprite, so a boss can be bigger than a tile
    #: without a second atlas grid. Whole numbers keep the pixels hard.
    sprite_scale: int = 1

    #: Immune to the ice tower's slow. Expressed as data rather than as a branch
    #: in the sim, which is what lets a new "resistant" creep exist without
    #: touching code. Poison is deliberately not covered by it -- see
    #: `apply_poison`.
    slow_immune: bool = False

    # --- boss only -----------------------------------------------------------
    #: Ticks between shields going up. Zero means it never shields, which is
    #: every creep but the warlord.
    shield_period: int = 0
    #: How long a shield lasts once up.
    shield_ticks: int = 0
    #: Damage multiplier while shielded. 0.25 means it takes a quarter.
    shield_reduction: float = 1.0

    @property
    def shields(self) -> bool:
        return self.shield_period > 0 and self.shield_ticks > 0

    @classmethod
    def from_dict(cls, creep_id: str, payload: dict) -> "CreepType":
        return cls(
            id=creep_id,
            name=payload.get("name", creep_id),
            sprite=payload.get("sprite", creep_id),
            hp=int(payload["hp"]),
            speed=float(payload["speed"]),
            armour=int(payload.get("armour", 0)),
            bounty=int(payload.get("bounty", 2)),
            leak_cost=int(payload.get("leak_cost", 1)),
            radius=float(payload.get("radius", 5.0)),
            sprite_scale=int(payload.get("sprite_scale", 1)),
            slow_immune=bool(payload.get("slow_immune", False)),
            shield_period=int(payload.get("shield_period", 0)),
            shield_ticks=int(payload.get("shield_ticks", 0)),
            shield_reduction=float(payload.get("shield_reduction", 1.0)),
        )


def load_creeps(path: Path) -> dict[str, CreepType]:
    """Read `data/creeps.json`.

    Keys starting with an underscore are comments. JSON has none of its own, and
    a content file is exactly where an explanation is most worth having.
    """
    payload = json.loads(path.read_text(encoding="utf-8"))
    return {
        key: CreepType.from_dict(key, value)
        for key, value in payload.items()
        if not key.startswith("_")
    }


# --- live state --------------------------------------------------------------
@dataclass
class Creep:
    """One thing on the path. Mutated in place by the sim, once per tick."""

    id: int
    type: CreepType
    hp: int

    #: Pixels walked along the route. The only position this thing has -- where
    #: it *is* comes from `route.point_at(distance)`. See core/path.py for why
    #: everything downstream gets simpler for it.
    distance: float = 0.0

    #: `distance` resolved into pixels, stamped on by the sim's move phase once
    #: per tick. Cached rather than recomputed because targeting, splash and the
    #: renderer all want it, and `point_at` is a binary search -- one lookup per
    #: creep per tick instead of one per tower per creep. Never write this
    #: yourself; write `distance` and let the sim resolve it.
    world_pos: Vec2 = ZERO

    #: Ticks of slow left, and how hard. Refreshed by a new ice hit rather
    #: than added to: two ice towers make a creep slow for longer, not slower,
    #: which stops a wall of them freezing the board solid.
    slow_ticks: int = 0
    slow_factor: float = 1.0

    #: Poison left in it: how long, how hard, how often, and how long until the
    #: next dose lands. Refreshed by the strongest rather than stacked, for the
    #: same reason the slow is -- see `apply_poison`.
    poison_ticks: int = 0
    poison_damage: int = 0
    poison_interval: int = 30
    #: Ticks until the next dose. Counted down separately from `poison_ticks`
    #: so a refresh extends the wound without re-rolling when it next bites.
    poison_next: int = 0
    #: Which tower gets the credit -- the bounty is paid to the world either
    #: way, but a kill event that names nothing cannot be shown.
    poison_source: int | None = None

    #: Boss only. `shield_cooldown` counts down to the next shield going up.
    shield_ticks: int = 0
    shield_cooldown: int = 0

    #: Cosmetic only. The renderer reads these; the sim never branches on them,
    #: which is what lets the feel pass be turned off without changing a wave.
    flash: int = 0
    last_hit_by: int | None = None

    @property
    def is_alive(self) -> bool:
        return self.hp > 0

    @property
    def is_slowed(self) -> bool:
        return self.slow_ticks > 0

    @property
    def is_poisoned(self) -> bool:
        return self.poison_ticks > 0 and self.poison_damage > 0

    @property
    def is_shielded(self) -> bool:
        return self.shield_ticks > 0

    @property
    def speed_now(self) -> float:
        """Pixels of route this tick, slow included."""
        return self.type.speed * (self.slow_factor if self.slow_ticks > 0 else 1.0)

    @property
    def radius(self) -> float:
        return self.type.radius

    @property
    def health_fraction(self) -> float:
        return max(0.0, min(1.0, self.hp / self.type.hp))

    def apply_slow(self, factor: float, ticks: int) -> None:
        """Take an ice hit.

        The *strongest* slow wins and its duration is refreshed, rather than the
        two multiplying. Stacking multiplicatively would let four cheap ice
        towers pin a wave in place forever, which is not a defense so much as an
        off switch.
        """
        if self.type.slow_immune or ticks <= 0:
            return
        if factor < self.slow_factor or self.slow_ticks <= 0:
            self.slow_factor = factor
        self.slow_ticks = max(self.slow_ticks, ticks)

    def apply_poison(
        self, damage: int, ticks: int, interval: int, source: int | None = None
    ) -> None:
        """Take a poison hit.

        The *strongest* dose wins and its duration is refreshed, exactly as the
        slow does and for exactly the same reason: doses that added up would
        make four cheap poison towers a delete button on anything slow enough to
        stand in front of them, which is not a defense so much as an off switch.

        Unlike the slow there is no immunity to it -- the warded creep ignores
        ice, and the point of poison is that it is the thing nothing shrugs off
        cheaply. Armour cannot stop it either; only a shield blunts it.
        """
        if damage <= 0 or ticks <= 0:
            return
        if damage > self.poison_damage or self.poison_ticks <= 0:
            self.poison_damage = damage
            self.poison_interval = max(1, interval)
            self.poison_source = source
            if self.poison_ticks <= 0:
                # A fresh wound waits out one interval before it first bites,
                # so poison is never an instant hit dressed up as a duration.
                self.poison_next = max(1, interval)
        self.poison_ticks = max(self.poison_ticks, ticks)

    def clear_poison(self) -> None:
        self.poison_ticks = 0
        self.poison_damage = 0
        self.poison_next = 0
        self.poison_source = None


def spawn(next_id: int, creep_type: CreepType) -> Creep:
    """A creep at the very start of the route.

    Boss shields start on cooldown, so the fight opens with a window where it
    can be hurt rather than with one where it cannot.
    """
    return Creep(
        id=next_id,
        type=creep_type,
        hp=creep_type.hp,
        shield_cooldown=creep_type.shield_period,
    )
