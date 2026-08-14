"""What you build, and what it is currently doing.

Same content/state split as `creeps.py`: `Stats` and `TowerType` are immutable
data from `data/towers.json`, `Tower` is one live turret on a plot.

**A tower is a base plus three tracks.** Upgrading does not step a tower up a
ladder -- it buys a level on one of `damage`, `speed` or `spread`, and the shot
the sim reads is the base with every purchased level laid over it. Two towers of
the same type on the same board can therefore be genuinely different weapons,
which is the whole point: the question stops being "can I afford the next one?"
and becomes "does this plot want reach, cadence or coverage?"

Three rules hold the design up, and each one is checked in
`tests/test_towers.py` rather than trusted:

**An upgrade level is a stat table, never a multiplier.** Every level spells out
the absolute values it sets. Multipliers would make a level's worth depend on
what came before it, and would let a rebalance quietly produce an upgrade that
is worse than the thing below it.

**Tracks own disjoint fields.** `damage` owns whatever a tower's damage *is* --
the number for an arrow, the slow for an ice tower, the wound for a poison one.
`speed` owns `cooldown`. `spread` owns `shots`. Because no two tracks of one
tower write the same field, the order they are applied in cannot matter.

**Chaos is deterministic.** A `cycle` rotates a tower's shot through several
forms by a counter it keeps itself, never by the rng. Unpredictable to plan
around, identical on replay -- which is the only kind of chaos a puzzle can
afford.
"""

from __future__ import annotations

import dataclasses
import json
from dataclasses import dataclass, field
from pathlib import Path

from ..core.vec2 import Vec2

#: Fraction of everything sunk into a tower that selling gives back. Below 1 on
#: purpose: rebuilding for a new wave should cost something, or the optimal play
#: is to re-sell and re-place the whole board every wave.
SELL_REFUND = 0.6

#: The three things you may buy, in the one order the whole game uses -- the
#: inspector draws them in it, the keys are bound in it, and the bot breaks
#: ties on it. A tuple rather than a dict's keys so the order is a decision.
TRACKS = ("damage", "speed", "spread")

#: What each track is called on a build card and in a refusal. Data here rather
#: than in the HUD so the words cannot drift between the two.
TRACK_LABELS = {"damage": "damage", "speed": "fire rate", "spread": "spread"}


# --- content -----------------------------------------------------------------
@dataclass(frozen=True)
class Stats:
    """One resolved shot. Every number the sim reads about firing is here.

    Produced by `TowerType.stats_for`, never written by hand outside tests: a
    tower's base is one of these and so is the base with three upgrade levels
    laid over it, which is what lets `combat.py` take one type and never ask how
    a tower got that way.
    """

    damage: int
    #: Pixels from the tower's centre. A creep is in range if its centre is.
    range: float
    #: Ticks between shots. The single most powerful balance dial there is.
    cooldown: int

    #: How many bullets one cooldown buys, each at a different creep. What the
    #: spread track sells. See `combat.fire_towers` for what "different" means
    #: when there are fewer creeps in range than bullets.
    shots: int = 1

    #: Splash radius in pixels. Zero means single target. Splash damage is
    #: applied at full strength to everything caught -- falloff would be more
    #: realistic and would make the cannon impossible to reason about.
    splash: float = 0.0

    #: Ice. A factor below 1 slows; `slow_ticks` is how long for.
    slow_factor: float = 1.0
    slow_ticks: int = 0

    #: Poison. `poison_damage` lands every `poison_interval` ticks for
    #: `poison_ticks` of them, and armour does not apply to it -- see
    #: `combat.tick_poison`.
    poison_damage: int = 0
    poison_ticks: int = 0
    poison_interval: int = 30

    #: Armour this shot ignores. The laser's whole identity: it is the answer to
    #: an armoured boss precisely because armour does not apply to it.
    pierce: int = 0

    #: Pixels per tick of flight. Zero means hitscan -- the shot lands the tick
    #: it is fired. Flight time is what makes a fast creep genuinely harder to
    #: hit, so only the laser (a beam) is hitscan.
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

    @property
    def poisons(self) -> bool:
        return self.poison_damage > 0 and self.poison_ticks > 0

    @classmethod
    def from_dict(cls, payload: dict) -> "Stats":
        known = {f.name for f in dataclasses.fields(cls)}
        unknown = sorted(set(payload) - known - {"_note"})
        if unknown:
            # Caught here rather than ignored: a misspelled stat in a content
            # file is a tower that silently does not do the thing it says it
            # does, and nothing else in the game would ever complain.
            raise ValueError(f"unknown stat(s): {', '.join(unknown)}")
        return cls(**{key: value for key, value in payload.items() if key in known})


@dataclass(frozen=True)
class Upgrade:
    """One level on one track: what it costs, and which stats it sets.

    `changes` is stored as a tuple of pairs rather than a dict so an Upgrade
    stays hashable and immutable like everything else in the content layer.
    """

    cost: int
    changes: tuple[tuple[str, object], ...]

    def applied_to(self, stats: Stats) -> Stats:
        return dataclasses.replace(stats, **dict(self.changes))

    @property
    def fields(self) -> frozenset[str]:
        return frozenset(name for name, _ in self.changes)

    @classmethod
    def from_dict(cls, payload: dict) -> "Upgrade":
        """One level, or one mode of a `cycle` -- which is a level nobody buys,
        so the cost is optional here and demanded by `TowerType.from_dict`
        only of the levels that are actually for sale."""
        changes = tuple(
            (key, value)
            for key, value in payload.items()
            if key != "cost" and not key.startswith("_")
        )
        if not changes:
            raise ValueError("an upgrade level that changes nothing is not an upgrade")
        # Round-trips through Stats so a typo in a level is refused with the
        # same message a typo in a base would be.
        Stats.from_dict({"damage": 1, "range": 1, "cooldown": 1, **dict(changes)})
        return cls(cost=int(payload.get("cost", 0)), changes=changes)


@dataclass(frozen=True)
class TowerType:
    id: str
    name: str
    sprite: str
    #: What placing one costs. Upgrade prices live on the levels themselves.
    cost: int
    base: Stats
    #: Levels available on each track, cheapest first. A track a tower sells
    #: fewer of -- the laser stops at one level of spread -- is a design
    #: decision, and a track it does not sell at all is simply absent.
    tracks: dict[str, tuple[Upgrade, ...]] = field(default_factory=dict)
    #: Chaos only. Per-shot overrides, rotated by a counter on the tower. Empty
    #: means every shot is the same, which is every other tower.
    cycle: tuple[Upgrade, ...] = ()
    #: Default target policy, by name. Code lives in `targeting.py`; which one a
    #: tower uses is data, and the player can override it per tower.
    targeting: str = "first"
    #: One line shown on the build card. Content, so the palette does not have
    #: to hardcode what each tower is for.
    blurb: str = ""

    @property
    def build_cost(self) -> int:
        return self.cost

    def levels_on(self, track: str) -> int:
        """How many levels this tower sells on `track`. Zero means it has none."""
        return len(self.tracks.get(track, ()))

    def upgrade_cost(self, track: str, level: int) -> int | None:
        """Cost of going from `level` to the next one, or None if there is none."""
        rungs = self.tracks.get(track, ())
        if level >= len(rungs):
            return None
        return rungs[level].cost

    def stats_for(self, levels: dict[str, int]) -> Stats:
        """The base with every purchased level laid over it.

        Applied in `TRACKS` order for reproducibility, though the order cannot
        matter: no two tracks of one tower write the same field, and
        `tests/test_towers.py` fails the build if that stops being true.
        """
        stats = self.base
        for track in TRACKS:
            for rung in self.tracks.get(track, ())[: levels.get(track, 0)]:
                stats = rung.applied_to(stats)
        return stats

    def invested(self, levels: dict[str, int]) -> int:
        """Everything spent on a tower standing at these levels.

        Derived rather than tracked on the Tower. A running total on live state
        is one more thing that can disagree with the data after a rebalance --
        this cannot, because it *is* the data.
        """
        total = self.cost
        for track in TRACKS:
            for rung in self.tracks.get(track, ())[: levels.get(track, 0)]:
                total += rung.cost
        return total

    def refund(self, levels: dict[str, int]) -> int:
        return int(self.invested(levels) * SELL_REFUND)

    @classmethod
    def from_dict(cls, tower_id: str, payload: dict) -> "TowerType":
        if "base" not in payload:
            raise ValueError(f"tower '{tower_id}' has no base stats")
        try:
            base = Stats.from_dict(payload["base"])
            tracks = {
                name: tuple(Upgrade.from_dict(rung) for rung in rungs)
                for name, rungs in payload.get("upgrades", {}).items()
                if not name.startswith("_")
            }
            cycle = tuple(Upgrade.from_dict(mode) for mode in payload.get("cycle", ()))
        except (TypeError, ValueError) as exc:
            raise ValueError(f"tower '{tower_id}': {exc}") from exc

        unknown = sorted(set(tracks) - set(TRACKS))
        if unknown:
            raise ValueError(
                f"tower '{tower_id}' sells upgrade track(s) {', '.join(unknown)}; "
                f"the tracks are: {', '.join(TRACKS)}"
            )
        for name, rungs in tracks.items():
            for index, rung in enumerate(rungs):
                if rung.cost <= 0:
                    raise ValueError(
                        f"tower '{tower_id}' sells {name} level {index + 1} for "
                        f"{rung.cost} -- a free upgrade is one nobody decides about"
                    )

        return cls(
            id=tower_id,
            name=payload.get("name", tower_id),
            sprite=payload.get("sprite", tower_id),
            cost=int(payload["cost"]),
            base=base,
            tracks=tracks,
            cycle=cycle,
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

    #: Levels bought, by track. Absent means zero. The only thing that
    #: distinguishes two towers of the same type.
    levels: dict[str, int] = field(default_factory=dict)
    #: The resolved shot, cached. Recomputed by `refresh` on every purchase
    #: rather than on every read -- `fire_towers` asks for this once per tower
    #: per tick and rebuilding a frozen dataclass there would be the most
    #: expensive thing in the loop.
    stats: Stats | None = None

    #: Ticks until it may fire again.
    cooldown: int = 0
    #: Bullets this turret has ever sent. Sim state, not decoration: it is what
    #: indexes a chaos tower's cycle, so a replay must reproduce it exactly.
    shots_fired: int = 0

    #: Per-tower override of the type's default policy. Empty means "use the
    #: type's". Stored as a name rather than a function so a tower stays plain
    #: data that a save file could hold.
    policy: str = ""

    #: Cosmetic. Where the turret is pointing, eased toward its target by the
    #: renderer. The sim sets it on firing and otherwise ignores it -- a tower
    #: that has not finished turning still shoots.
    facing: float = 0.0
    muzzle_flash: int = 0

    def __post_init__(self) -> None:
        if self.stats is None:
            self.refresh()

    # --- what it currently is ------------------------------------------------
    def refresh(self) -> None:
        """Re-resolve the cached shot. Call after anything touches `levels`."""
        self.stats = self.type.stats_for(self.levels)

    def stats_for_shot(self, index: int = 0) -> Stats:
        """The stats for the `index`-th bullet of this volley.

        The same for every bullet unless the type has a `cycle`, in which case
        the mode advances per bullet -- so a chaos tower with spread sends
        several different shots at once, which is the tower working as intended
        rather than an accident of the loop.
        """
        if not self.type.cycle:
            assert self.stats is not None
            return self.stats
        mode = self.type.cycle[(self.shots_fired + index) % len(self.type.cycle)]
        assert self.stats is not None
        return mode.applied_to(self.stats)

    def level(self, track: str) -> int:
        return self.levels.get(track, 0)

    @property
    def total_level(self) -> int:
        """Levels bought across every track. What the pips under a turret read."""
        return sum(self.levels.values())

    @property
    def range(self) -> float:
        assert self.stats is not None
        return self.stats.range

    @property
    def shots(self) -> int:
        assert self.stats is not None
        return max(1, self.stats.shots)

    # --- what it may still buy -----------------------------------------------
    def can_upgrade(self, track: str) -> bool:
        return self.level(track) < self.type.levels_on(track)

    @property
    def has_any_upgrade(self) -> bool:
        return any(self.can_upgrade(track) for track in TRACKS)

    def upgrade_cost(self, track: str) -> int | None:
        return self.type.upgrade_cost(track, self.level(track))

    def cheapest_upgrade(self) -> str | None:
        """Which track a plain "upgrade this" buys.

        Ties break on `TRACKS` order rather than on whichever the dict yielded
        first, so clicking a tower twice is a decision the player can predict.
        """
        options = [
            (self.upgrade_cost(track), index, track)
            for index, track in enumerate(TRACKS)
            if self.can_upgrade(track)
        ]
        if not options:
            return None
        return min(options)[2]

    @property
    def refund(self) -> int:
        return self.type.refund(self.levels)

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
        cooldown=tower_type.base.cooldown,
    )
