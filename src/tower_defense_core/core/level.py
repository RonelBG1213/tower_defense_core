"""One map: a tile grid, the plots you may build on, and what attacks it.

Tiles are stored as one character per cell in a tuple of strings. That reads as a
picture in the JSON file, which matters when maps are generated from short
descriptions and there is no editor to draw them in -- a map you can proofread by
looking at it is a map you can fix without tooling.

    #############
    #..T.....T..#      #  rock (scenery, not buildable)
    S,,,,,,,,,,,#      .  grass (open ground, not buildable)
    #..T.....,..#      ,  path
    #..T.....,,,X      T  build plot
    #############      S  spawn    X  goal

The grid decides three things and no more: where the route runs, where a tower
may stand, and what to draw. Everything else in the game moves in float pixels.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import NamedTuple

from .path import GOAL, PATH, PATH_CHARS, SPAWN, Route, RouteError, trace_route
from .vec2 import Vec2

GRASS = "."
ROCK = "#"
PLOT = "T"

#: Every character a map may contain. Anything else is a typo, and a typo that
#: silently becomes scenery is a typo you find by wondering why a tower will not
#: go somewhere.
LEGAL_CHARS = frozenset({GRASS, ROCK, PLOT, PATH, SPAWN, GOAL})


class WaveSpec(NamedTuple):
    """One group of creeps in a wave. Content, not state.

    A wave is a tuple of these, so "six grunts then two brutes behind them" is
    two specs rather than a special case. The live counter that turns a spec
    into spawns over time is `game.waves.Schedule` -- this is just the recipe.
    """

    creep_id: str
    count: int
    #: Ticks between one creep in this group and the next.
    spacing: int
    #: Ticks to wait after the previous group finishes before this one starts.
    #: Non-zero is how you put brutes *behind* grunts rather than among them.
    lead_in: int = 0


class Wave(NamedTuple):
    groups: tuple[WaveSpec, ...]
    #: Gold paid for clearing this wave, on top of the per-kill bounties. This is
    #: the dial that decides how fast the player's defense can grow.
    bounty: int = 0

    @property
    def creep_count(self) -> int:
        return sum(group.count for group in self.groups)


@dataclass(frozen=True)
class Level:
    """An immutable map. The live state of a play-through lives in `game.world`."""

    name: str
    rows: tuple[str, ...]
    waves: tuple[Wave, ...]
    starting_gold: int = 60
    #: Only read on the first map of a campaign; after that lives carry over.
    starting_lives: int = 20
    tile: int = 16

    # --- dimensions ----------------------------------------------------------
    @property
    def width(self) -> int:
        return len(self.rows[0]) if self.rows else 0

    @property
    def height(self) -> int:
        return len(self.rows)

    @property
    def pixel_size(self) -> tuple[int, int]:
        return (self.width * self.tile, self.height * self.tile)

    # --- reading the grid ----------------------------------------------------
    def char_at(self, tx: int, ty: int) -> str:
        """Out of bounds reads as rock, so callers never need a bounds check."""
        if ty < 0 or ty >= self.height or tx < 0 or tx >= self.width:
            return ROCK
        return self.rows[ty][tx]

    def is_path(self, tx: int, ty: int) -> bool:
        return self.char_at(tx, ty) in PATH_CHARS

    def is_plot(self, tx: int, ty: int) -> bool:
        """A tile a tower may be built on -- terrain only.

        Whether a *particular* plot is free right now is a question about the
        world, not the map, and lives in `game.world.World.tower_at`.
        """
        return self.char_at(tx, ty) == PLOT

    def plots(self) -> tuple[tuple[int, int], ...]:
        """Every buildable tile, in reading order.

        Order is fixed rather than incidental: the balance bot builds down this
        list, so a map whose plots reshuffled would change what the bot does and
        make the balance numbers meaningless.
        """
        # Via char_at rather than direct indexing: `width` comes from row 0, and
        # a ragged map is exactly the case `problems()` needs to survive long
        # enough to complain about.
        return tuple(
            (x, y)
            for y in range(self.height)
            for x in range(self.width)
            if self.char_at(x, y) == PLOT
        )

    def _find(self, char: str) -> tuple[int, int] | None:
        for y, row in enumerate(self.rows):
            x = row.find(char)
            if x != -1:
                return (x, y)
        return None

    @property
    def spawn_tile(self) -> tuple[int, int] | None:
        return self._find(SPAWN)

    @property
    def goal_tile(self) -> tuple[int, int] | None:
        return self._find(GOAL)

    # --- geometry ------------------------------------------------------------
    def tile_at(self, pos: Vec2) -> tuple[int, int]:
        return (int(pos.x // self.tile), int(pos.y // self.tile))

    def tile_center(self, tx: int, ty: int) -> Vec2:
        """Centre of a tile in world pixels. Towers sit here, not on a corner --
        a turret drawn from a corner aims from somewhere it visibly is not."""
        half = self.tile / 2.0
        return Vec2(tx * self.tile + half, ty * self.tile + half)

    def route(self) -> Route:
        """The traced path. Raises `RouteError` on a map that does not describe one.

        Recomputed on each call, which is fine because there are exactly two
        callers: `problems()` at load time and `World.__init__` once per map.
        Nothing in the tick loop touches this.
        """
        return trace_route(self.rows, self.tile)

    # --- validation ----------------------------------------------------------
    def problems(self, known_creeps: frozenset[str] | None = None) -> list[str]:
        """Everything wrong with this map, in plain words.

        Returned rather than raised so a tool can report all of them at once and
        the player sees every mistake in one go. Loading a broken map is allowed;
        starting a game on one is not -- `main.py` refuses.

        `known_creeps` is optional because geometry can be checked without the
        content files loaded, which is what lets `tools/make_level.py` validate
        what it just wrote without pulling in the bestiary.
        """
        issues: list[str] = []
        if not self.rows:
            return ["the map has no rows at all"]
        if len({len(row) for row in self.rows}) != 1:
            # Returned alone rather than collected with the rest. On a ragged
            # grid every other check is reading tiles that may not exist, and a
            # list of downstream confusion buries the one mistake that caused it.
            return ["rows are not all the same length"]

        for y, row in enumerate(self.rows):
            for x, cell in enumerate(row):
                if cell not in LEGAL_CHARS:
                    legal = " ".join(sorted(LEGAL_CHARS))
                    issues.append(f"unknown tile {cell!r} at ({x}, {y}); legal tiles are: {legal}")

        try:
            self.route()
        except RouteError as exc:
            issues.append(str(exc))

        if not self.plots():
            issues.append("there is nowhere to build -- the map has no 'T' plots")

        if not self.waves:
            issues.append("there is nothing to defend against -- the map has no waves")
        for index, wave in enumerate(self.waves, start=1):
            if not wave.groups:
                issues.append(f"wave {index} is empty")
            for group in wave.groups:
                if group.count <= 0:
                    issues.append(f"wave {index} sends {group.count} {group.creep_id}")
                if group.spacing <= 0:
                    issues.append(
                        f"wave {index} spaces {group.creep_id} {group.spacing} ticks apart; "
                        "a spacing of zero stacks the whole group on one point"
                    )
                if known_creeps is not None and group.creep_id not in known_creeps:
                    known = ", ".join(sorted(known_creeps))
                    issues.append(
                        f"wave {index} sends '{group.creep_id}', which is not in creeps.json; "
                        f"known creeps: {known}"
                    )

        if self.starting_lives <= 0:
            issues.append(f"the map starts with {self.starting_lives} lives")

        return issues

    @property
    def is_playable(self) -> bool:
        return not self.problems()
