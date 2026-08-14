"""Everything one map in progress consists of, in one object.

`World` owns state and answers questions about it. It does not advance time --
that is `sim.step`. The split is what makes the sim testable: a test builds a
world, feeds it a list of commands, steps it a known number of ticks, and
asserts on what it finds, with no window, no clock and no mouse anywhere in the
picture.

Randomness lives here, in one seeded `Random`. Nothing anywhere else may call
the module-level `random` functions; if it did, a seeded map would stop
replaying and every balance number in the README would become a coin toss.

(As it happens the sim currently consults the rng for nothing at all -- there is
no damage variance and no spawn jitter, and a map is fully determined by its
data and the player's commands. The rng is here because the first piece of
variance anyone adds must go through a seeded one, and retrofitting that after
the fact means finding every `random.` call in the codebase.)
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from enum import Enum

from ..core.campaign import Campaign
from ..core.level import Level
from ..core.path import Route
from ..core.spatial import SpatialHash
from ..core.vec2 import Vec2
from .creeps import Creep, CreepType, spawn
from .events import Event
from .towers import Stats, Tower, TowerType, build as build_tower
from .waves import Schedule

#: Ticks of quiet before a wave releases itself. Long enough to spend a wave's
#: earnings without pausing, short enough that a player who wants to get on with
#: it uses the early-call bonus rather than sitting through it.
INTERWAVE_TICKS = 420

#: Cell a little wider than the longest tower range in the game, so a targeting
#: query sweeps four buckets at worst.
GRID_CELL = 112


class Outcome(str, Enum):
    RUNNING = "running"
    WON = "won"
    LOST = "lost"


@dataclass
class Projectile:
    id: int
    owner_id: int
    #: Which creep this is homing on. The shot keeps flying if the creep dies --
    #: see `combat.resolve_projectiles`.
    target_id: int
    pos: Vec2
    #: Where it is currently headed. Refreshed each tick from the target while
    #: the target lives, then frozen.
    aim: Vec2
    speed: float
    #: The resolved shot that fired it, carried whole rather than copied field
    #: by field. A shell in flight when its tower is sold or upgraded still
    #: lands as the shot that was paid for, which is both fairer and simpler
    #: than looking the tower back up -- and for a chaos tower it is the only
    #: way to know which of its modes this particular shell was.
    stats: Stats
    ticks_left: int
    sprite: str = "bolt"


class World:
    def __init__(
        self,
        level: Level,
        tower_types: dict[str, TowerType],
        creep_types: dict[str, CreepType],
        seed: int = 0,
        carry_lives: int | None = None,
    ) -> None:
        """One map in progress.

        `carry_lives` is the lives the player arrives with -- the whole of the
        carry-over mechanism between maps. None means a fresh start on this
        map's own `starting_lives`, which is what a standalone map and every
        test that predates the campaign layer expect.
        """
        self.level = level
        self.tower_types = tower_types
        self.creep_types = creep_types
        self.rng = random.Random(seed)
        self.seed = seed

        # Traced once, here. Every map has already been through Level.problems()
        # by this point, so a RouteError escaping is a programming mistake
        # rather than bad content, and should not be swallowed.
        self.route: Route = level.route()

        self.tick = 0
        self.outcome = Outcome.RUNNING

        self.gold = level.starting_gold
        self.lives = level.starting_lives if carry_lives is None else max(1, carry_lives)

        self.towers: list[Tower] = []
        self.towers_by_tile: dict[tuple[int, int], Tower] = {}
        self.creeps: list[Creep] = []
        self.projectiles: list[Projectile] = []
        self.events: list[Event] = []

        self.grid: SpatialHash = SpatialHash(cell=GRID_CELL)

        #: Which wave comes next, 0-based. Equal to len(level.waves) once they
        #: have all been sent.
        self.wave_index = 0
        #: The wave playing out, or None during the gap between waves.
        self.schedule: Schedule | None = None
        #: Ticks until the next wave releases itself.
        self.interwave = INTERWAVE_TICKS

        self._next_id = 0

        #: Ticks the presentation layer should freeze on, and how hard to shake.
        #: The sim writes them and never reads them back -- see events.py.
        self.hitstop = 0
        self.shake = 0

    # --- ids -----------------------------------------------------------------
    def take_id(self) -> int:
        self._next_id += 1
        return self._next_id

    # --- queries -------------------------------------------------------------
    @property
    def wave_running(self) -> bool:
        return self.schedule is not None

    @property
    def waves_total(self) -> int:
        return len(self.level.waves)

    @property
    def wave_number(self) -> int:
        """1-based, for the HUD.

        `wave_index` points at the wave being played *or* the next one to come,
        so the same +1 covers both readings: "wave 3 of 8" mid-wave, and the
        wave you are about to face during the gap -- which is what a player
        wants to know while deciding what to build. Clamped at the top so a
        cleared map reads "8 of 8" rather than "9 of 8".
        """
        return min(self.wave_index + 1, self.waves_total)

    @property
    def all_waves_sent(self) -> bool:
        return self.wave_index >= self.waves_total and not self.wave_running

    def tower_at(self, tile: tuple[int, int]) -> Tower | None:
        return self.towers_by_tile.get(tile)

    def creep_by_id(self, creep_id: int) -> Creep | None:
        for creep in self.creeps:
            if creep.id == creep_id:
                return creep
        return None

    def creeps_near(self, pos: Vec2, radius: float):
        """Broadphase neighbours. Candidates, not hits -- test them properly."""
        return self.grid.query(pos, radius)

    def rebuild_index(self) -> None:
        self.grid.rebuild(self.creeps, lambda creep: creep.world_pos)

    def living_creeps(self) -> list[Creep]:
        return [creep for creep in self.creeps if creep.is_alive]

    def leader_distance(self) -> float:
        """How far along the furthest creep is. What the HUD's danger bar reads."""
        return max((creep.distance for creep in self.creeps), default=0.0)

    # --- mutation the sim drives ---------------------------------------------
    def emit(self, event: Event) -> None:
        self.events.append(event)

    def drain_events(self) -> list[Event]:
        """Hand over this tick's events and forget them.

        The presentation layer should call this every frame. If it does not, the
        list is cleared at the top of the next step regardless, so an
        uncollected event is lost rather than leaked.
        """
        drained = self.events
        self.events = []
        return drained

    def spawn_creep(self, creep_type: CreepType) -> Creep:
        creep = spawn(self.take_id(), creep_type)
        creep.world_pos = self.route.point_at(0.0)
        self.creeps.append(creep)
        return creep

    def place_tower(self, tile: tuple[int, int], tower_type: TowerType) -> Tower:
        """Put a tower on a plot. Legality is the caller's problem -- ask
        `economy.check_build` first; this does what it is told."""
        tower = build_tower(
            self.take_id(), tower_type, tile, self.level.tile_center(*tile)
        )
        self.towers.append(tower)
        self.towers_by_tile[tile] = tower
        return tower

    def remove_tower(self, tower: Tower) -> None:
        self.towers.remove(tower)
        self.towers_by_tile.pop(tower.tile, None)

    def launch(self, tower: Tower, target: Creep, stats: Stats | None = None) -> None:
        """Put one bullet in the air.

        `stats` is passed in rather than read off the tower because a volley's
        bullets are not necessarily the same shot -- a chaos tower's second
        bullet is a different mode from its first.
        """
        shot = stats if stats is not None else tower.stats_for_shot(0)
        self.projectiles.append(
            Projectile(
                id=self.take_id(),
                owner_id=tower.id,
                target_id=target.id,
                # Born on the tower rather than clear of it: a tower has no body
                # for its own shot to overlap, and starting the sprite at the
                # muzzle is what makes the shot read as coming from the turret.
                pos=tower.pos,
                aim=target.world_pos,
                speed=shot.projectile_speed,
                stats=shot,
                ticks_left=shot.projectile_lifetime,
                sprite=shot.projectile_sprite,
            )
        )

    def begin_wave(self) -> Schedule:
        schedule = Schedule.for_wave(self.level.waves[self.wave_index])
        self.schedule = schedule
        return schedule


def new_world(
    level: Level,
    tower_types: dict[str, TowerType],
    creep_types: dict[str, CreepType],
    seed: int = 0,
    carry_lives: int | None = None,
) -> World:
    """Convenience for the many callers that just want a world for one map."""
    return World(level, tower_types, creep_types, seed=seed, carry_lives=carry_lives)


def world_for_campaign(
    campaign: Campaign,
    index: int,
    tower_types: dict[str, TowerType],
    creep_types: dict[str, CreepType],
    seed: int = 0,
    carry_lives: int | None = None,
) -> World:
    return World(
        campaign[index],
        tower_types,
        creep_types,
        seed=seed,
        carry_lives=carry_lives,
    )
