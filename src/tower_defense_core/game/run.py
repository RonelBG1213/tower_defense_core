"""A campaign in progress: one map at a time, with lives carrying between them.

`World` knows about one map. `Run` knows about four, and about the single rule
that turns them into one arc rather than four separate games -- **lives carry,
gold does not** (see `core/campaign.py` for why).

Everything here is still pygame-free and still driven one `Command` per tick, so
`tools/balance.py` can play a hundred whole campaigns in the time it takes to
render one frame of a real one.
"""

from __future__ import annotations

from enum import Enum

from ..core.campaign import Campaign
from .command import NOTHING, Command
from .creeps import CreepType
from .sim import step as step_world
from .towers import TowerType
from .world import Outcome, World


class RunOutcome(str, Enum):
    RUNNING = "running"
    WON = "won"
    LOST = "lost"


class Run:
    """A campaign being played.

    Owns the current `World` and replaces it when a map is cleared. Callers hold
    the `Run` and read `run.world` rather than caching the world, because the
    object identity changes at every map boundary.
    """

    def __init__(
        self,
        campaign: Campaign,
        tower_types: dict[str, TowerType],
        creep_types: dict[str, CreepType],
        seed: int = 0,
        start_index: int = 0,
        carry_lives: int | None = None,
    ) -> None:
        """`start_index` jumps straight to a map, for tuning.

        A run started that way arrives with that map's own `starting_lives`
        rather than with whatever three maps of damage would have left, so it is
        deliberately *not* the same game as reaching that map through a
        campaign. `--map` says so, and so does the README.
        """
        self.campaign = campaign
        self.tower_types = tower_types
        self.creep_types = creep_types
        self.seed = seed

        self.map_index = start_index
        self.outcome = RunOutcome.RUNNING
        #: Ticks across the whole campaign, not reset per map. What the end
        #: screen reports and what the balance tool measures.
        self.total_ticks = 0

        self.world = self._world_for(start_index, carry_lives)

    # --- queries -------------------------------------------------------------
    @property
    def map_number(self) -> int:
        """1-based, for the HUD."""
        return self.map_index + 1

    @property
    def maps_total(self) -> int:
        return len(self.campaign)

    @property
    def lives(self) -> int:
        return self.world.lives

    @property
    def is_over(self) -> bool:
        return self.outcome is not RunOutcome.RUNNING

    @property
    def on_last_map(self) -> bool:
        return self.map_index >= self.maps_total - 1

    # --- driving -------------------------------------------------------------
    def step(self, command: Command = NOTHING) -> None:
        """One tick. Advances to the next map, or ends the run, when a map ends.

        The map transition happens *inside* the same tick the map was won, so a
        caller stepping in a loop never observes a world sitting in the WON
        state with nothing happening -- which would otherwise be a frame where
        input is accepted against a finished map.
        """
        if self.is_over:
            return

        step_world(self.world, command)
        self.total_ticks += 1

        if self.world.outcome is Outcome.LOST:
            self.outcome = RunOutcome.LOST
        elif self.world.outcome is Outcome.WON:
            self._map_cleared()

    def _map_cleared(self) -> None:
        if self.on_last_map:
            self.outcome = RunOutcome.WON
            return

        carried = self.campaign.lives_after_clearing(self.map_index, self.world.lives)
        self.map_index += 1
        self.world = self._world_for(self.map_index, carried)

    def _world_for(self, index: int, carry_lives: int | None) -> World:
        return World(
            self.campaign[index],
            self.tower_types,
            self.creep_types,
            # Offset by the map index so two maps in one campaign do not share a
            # random stream. Nothing consults the rng today, but a run where map
            # 2 and map 3 rolled identically would be a subtle and confusing bug
            # to acquire later.
            seed=self.seed + index,
            carry_lives=carry_lives,
        )
