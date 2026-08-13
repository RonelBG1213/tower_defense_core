"""What you build, and what it is currently doing.

Same content/state split as `creeps.py`: `TowerType` and `Tier` are immutable
data from `data/towers.json`, `Tower` is one live turret on a plot.

**A tower is its tiers.** Upgrading does not add a modifier on top of a base --
it swaps to the next `Tier` wholesale, and every number the sim reads comes from
the current one. That is why an upgrade can change a tower's *character* (a
tier-3 cannon with a wider splash, a tier-3 frost that finally does real damage)
rather than only its magnitude, and why there is no arithmetic anywhere that
could make tier 2 accidentally worse than tier 1.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from ..core.vec2 import Vec2

#: Fraction of everything sunk into a tower that selling gives back. Below 1 on
#: purpose: rebuilding for a new wave should cost something, or the optimal play
#: is to re-sell and re-place the whole board every wave.
SELL_REFUND = 0.6


# --- content -----------------------------------------------------------------
@dataclass(frozen=True)
class Tier:
    """One rung of a tower. Every number the sim reads about a shot is here."""

    #: Cost of *reaching* this tier from the one below (or of building, at tier 0).
    cost: int
    damage: int
    #: Pixels from the tower's centre. A creep is in range if its centre is.
    range: float
    #: Ticks between shots. The single most powerful balance dial there is.
    cooldown: int

    #: Splash radius in pixels. Zero means single target. Splash damage is
    #: applied at full strength to everything caught -- falloff would be more
    #: realistic and would make the cannon impossible to reason about.
    splash: float = 0.0

    #: Frost. A factor below 1 slows; `slow_ticks` is how long for.
    slow_factor: float = 1.0
    slow_ticks: int = 0

    #: Armour this shot ignores. The tesla's whole identity: it is the answer to
    #: an armoured boss precisely because armour does not apply to it.
    pierce: int = 0

    #: Pixels per tick of flight. Zero means hitscan -- the shot lands the tick
    #: it is fired. Flight time is what makes a fast creep genuinely harder to
    #: hit, so only the tesla (a beam) is hitscan.
    projectile_speed: float = 0.0
    projectile_sprite: str = "bolt"
    #: Ticks a shot may fly before giving up. Guards against a target dying
    #: mid-flight leaving a projectile crossing the map forever.
    projectile_lifetime: int = 120

    @property
    def is_hitscan(self) -> bool:
        return self.projectile_speed <= 0.0

    @property
    def slows(self) -> bool:
        return self.slow_factor < 1.0 and self.slow_ticks > 0

    @classmethod
    def from_dict(cls, payload: dict) -> "Tier":
        return cls(
            cost=int(payload["cost"]),
            damage=int(payload["damage"]),
            range=float(payload["range"]),
            cooldown=int(payload["cooldown"]),
            splash=float(payload.get("splash", 0.0)),
            slow_factor=float(payload.get("slow_factor", 1.0)),
            slow_ticks=int(payload.get("slow_ticks", 0)),
            pierce=int(payload.get("pierce", 0)),
            projectile_speed=float(payload.get("projectile_speed", 0.0)),
            projectile_sprite=payload.get("projectile_sprite", "bolt"),
            projectile_lifetime=int(payload.get("projectile_lifetime", 120)),
        )


@dataclass(frozen=True)
class TowerType:
    id: str
    name: str
    sprite: str
    tiers: tuple[Tier, ...]
    #: Default target policy, by name. Code lives in `targeting.py`; which one a
    #: tower uses is data, and the player can override it per tower.
    targeting: str = "first"
    #: One line shown on the build card. Content, so the palette does not have
    #: to hardcode what each tower is for.
    blurb: str = ""

    @property
    def build_cost(self) -> int:
        return self.tiers[0].cost

    @property
    def max_tier(self) -> int:
        return len(self.tiers) - 1

    def upgrade_cost(self, tier_index: int) -> int | None:
        """Cost to go one rung up, or None at the top."""
        if tier_index >= self.max_tier:
            return None
        return self.tiers[tier_index + 1].cost

    def invested_through(self, tier_index: int) -> int:
        """Everything spent on a tower standing at this tier.

        Derived rather than tracked on the Tower. A running total on live state
        is one more thing that can disagree with the data after a rebalance --
        this cannot, because it *is* the data.
        """
        return sum(tier.cost for tier in self.tiers[: tier_index + 1])

    def refund(self, tier_index: int) -> int:
        return int(self.invested_through(tier_index) * SELL_REFUND)

    @classmethod
    def from_dict(cls, tower_id: str, payload: dict) -> "TowerType":
        tiers = tuple(Tier.from_dict(entry) for entry in payload["tiers"])
        if not tiers:
            raise ValueError(f"tower '{tower_id}' has no tiers")
        return cls(
            id=tower_id,
            name=payload.get("name", tower_id),
            sprite=payload.get("sprite", tower_id),
            tiers=tiers,
            targeting=payload.get("targeting", "first"),
            blurb=payload.get("blurb", ""),
        )


def load_towers(path: Path) -> dict[str, TowerType]:
    """Read `data/towers.json`. Underscore-prefixed keys are comments."""
    payload = json.loads(path.read_text(encoding="utf-8"))
    return {
        key: TowerType.from_dict(key, value)
        for key, value in payload.items()
        if not key.startswith("_")
    }


# --- live state --------------------------------------------------------------
@dataclass
class Tower:
    """One turret on one plot."""

    id: int
    type: TowerType
    tile: tuple[int, int]
    pos: Vec2

    tier_index: int = 0
    #: Ticks until it may fire again.
    cooldown: int = 0

    #: Per-tower override of the type's default policy. Empty means "use the
    #: type's". Stored as a name rather than a function so a tower stays plain
    #: data that a save file could hold.
    policy: str = ""

    #: Cosmetic. Where the turret is pointing, eased toward its target by the
    #: renderer. The sim sets it on firing and otherwise ignores it -- a tower
    #: that has not finished turning still shoots.
    facing: float = 0.0
    muzzle_flash: int = 0

    @property
    def tier(self) -> Tier:
        return self.type.tiers[self.tier_index]

    @property
    def range(self) -> float:
        return self.tier.range

    @property
    def can_upgrade(self) -> bool:
        return self.tier_index < self.type.max_tier

    @property
    def upgrade_cost(self) -> int | None:
        return self.type.upgrade_cost(self.tier_index)

    @property
    def refund(self) -> int:
        return self.type.refund(self.tier_index)

    @property
    def target_policy(self) -> str:
        return self.policy or self.type.targeting

    def in_range(self, point: Vec2) -> bool:
        return self.pos.distance_sq_to(point) <= self.range * self.range


def build(next_id: int, tower_type: TowerType, tile: tuple[int, int], pos: Vec2) -> Tower:
    """A freshly placed tower.

    It starts **on cooldown**, and that is deliberate: without it, dropping a
    tower on top of a creep already inside its range deletes that creep on the
    same tick the gold leaves your hand, which turns a defense into an
    instant-cast spell. Paying the first cooldown makes placement a decision you
    make ahead of a wave rather than during one.
    """
    return Tower(
        id=next_id,
        type=tower_type,
        tile=tile,
        pos=pos,
        cooldown=tower_type.tiers[0].cooldown,
    )
