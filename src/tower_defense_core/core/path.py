"""The route creeps walk, traced out of the map picture.

A map is a grid of characters so it can be proofread by eye. That is good for
authoring and useless for movement, so this module turns the picture into an
ordered list of waypoints exactly once, at load time, and everything downstream
works in pixels along that line.

**Creeps move along a scalar, not in free 2D.** A creep owns one float -- how far
it has walked -- and its position is `route.point_at(distance)`. Four things fall
out of that and they are the reason the rest of the game is small:

* creeps never collide with each other or with terrain, so there is no
  separation pass and no wall sweep;
* `distance` *is* the ordering along the path, so "the creep nearest the goal" --
  the classic *first* targeting policy -- is a max, not a search;
* a leak is exactly `distance >= route.length`;
* two creeps of the same type spawned N ticks apart stay exactly N ticks apart
  forever, which is what makes a wave schedule mean anything.

The trace is deliberately strict. A branching path has no correct answer, so
rather than guess it refuses and says where the branch is.
"""

from __future__ import annotations

import bisect
from dataclasses import dataclass

from .vec2 import Vec2

#: Grid characters. The route runs from the one S to the one X across ',' cells.
PATH = ","
SPAWN = "S"
GOAL = "X"

#: Everything a creep can stand on. Note plots and grass are *not* in here -- a
#: tower never blocks the route because the route never goes near one.
PATH_CHARS = frozenset({PATH, SPAWN, GOAL})

#: Four-connectivity, in a fixed order. Diagonals are not path steps: allowing
#: them makes "exactly two neighbours" ambiguous at every corner, and a diagonal
#: step through the gap between two rocks looks like a bug even when it is not.
NEIGHBOURS = ((1, 0), (-1, 0), (0, 1), (0, -1))


class RouteError(ValueError):
    """The picture does not describe one unambiguous path from S to X."""


@dataclass(frozen=True)
class Route:
    """An ordered line through the map, measured in pixels.

    `cumulative[i]` is the distance from the start to `waypoints[i]`, so
    `cumulative[-1]` is the total length. Precomputed because `point_at` runs
    once per creep per tick and re-summing the segments every time would make
    movement cost grow with how long the path is.
    """

    waypoints: tuple[Vec2, ...]
    cumulative: tuple[float, ...]

    @classmethod
    def from_waypoints(cls, waypoints: tuple[Vec2, ...]) -> "Route":
        if len(waypoints) < 2:
            raise RouteError("a route needs at least two waypoints")
        running = [0.0]
        for previous, current in zip(waypoints, waypoints[1:]):
            running.append(running[-1] + previous.distance_to(current))
        return cls(waypoints=waypoints, cumulative=tuple(running))

    @property
    def length(self) -> float:
        return self.cumulative[-1]

    @property
    def start(self) -> Vec2:
        return self.waypoints[0]

    @property
    def end(self) -> Vec2:
        return self.waypoints[-1]

    def point_at(self, distance: float) -> Vec2:
        """Position `distance` pixels along the route.

        Clamped at both ends rather than raising. Before the start is where a
        creep waiting to spawn sits; past the end is a creep that has leaked and
        is about to be removed, and asking it to draw itself one last time
        should not be an error.
        """
        if distance <= 0.0:
            return self.waypoints[0]
        if distance >= self.length:
            return self.waypoints[-1]

        # bisect_right, then step back one: we want the segment this distance
        # falls *inside*, and a distance landing exactly on a waypoint belongs
        # to the segment leaving it, not the one arriving.
        index = bisect.bisect_right(self.cumulative, distance) - 1
        index = min(index, len(self.waypoints) - 2)

        segment_start = self.cumulative[index]
        segment_length = self.cumulative[index + 1] - segment_start
        if segment_length <= 0.0:
            return self.waypoints[index]

        t = (distance - segment_start) / segment_length
        return self.waypoints[index].lerp(self.waypoints[index + 1], t)

    def direction_at(self, distance: float) -> Vec2:
        """Unit heading at this point along the route. Renderer-facing."""
        clamped = max(0.0, min(distance, self.length))
        index = bisect.bisect_right(self.cumulative, clamped) - 1
        index = max(0, min(index, len(self.waypoints) - 2))
        return (self.waypoints[index + 1] - self.waypoints[index]).normalized()

    def fraction_at(self, distance: float) -> float:
        """0 at the spawn, 1 at the goal. What the HUD's progress pips read."""
        if self.length <= 0.0:
            return 1.0
        return max(0.0, min(1.0, distance / self.length))


# --- tracing -----------------------------------------------------------------
def trace_tiles(rows: tuple[str, ...]) -> tuple[tuple[int, int], ...]:
    """Ordered path tiles from S to X.

    Raises `RouteError` with a specific complaint rather than returning a guess.
    Every failure here is an authoring mistake in the picture, and the tile
    coordinates in the message are what make it findable.
    """
    spawns = _find_all(rows, SPAWN)
    goals = _find_all(rows, GOAL)

    if len(spawns) != 1:
        raise RouteError(f"need exactly one '{SPAWN}' spawn, found {len(spawns)}")
    if len(goals) != 1:
        raise RouteError(f"need exactly one '{GOAL}' goal, found {len(goals)}")

    start, goal = spawns[0], goals[0]
    path_cells = set(_find_all(rows, PATH)) | {start, goal}

    degrees = {
        cell: sum(1 for _ in _path_neighbours(cell, path_cells)) for cell in path_cells
    }

    # Branches are reported before dead ends, and that ordering is the whole
    # point. A T-junction produces both complaints at once -- three tiles meet
    # at the fork, and the stub hanging off it ends in a tile touching only one.
    # The fork is the mistake; the stub is a symptom, and reporting the symptom
    # sends the author to the wrong end of the map.
    for cell in sorted(path_cells):
        if degrees[cell] > 2:
            raise RouteError(
                f"the path tile at {cell} touches {degrees[cell]} path tiles; it must "
                "touch exactly 2 -- a branching path has no single route through it"
            )

    for cell in sorted(path_cells):
        degree = degrees[cell]
        if cell in (start, goal):
            if degree != 1:
                which = "spawn" if cell == start else "goal"
                raise RouteError(
                    f"the {which} at {cell} touches {degree} path tiles; it must touch exactly 1"
                )
        elif degree != 2:
            raise RouteError(
                f"the path tile at {cell} touches {degree} path tiles; it must touch "
                "exactly 2 (a dead end is not a route)"
            )

    ordered = _walk(start, goal, path_cells)

    if len(ordered) != len(path_cells):
        stranded = sorted(path_cells - set(ordered))
        raise RouteError(
            f"{len(stranded)} path tile(s) are not connected to the route, "
            f"starting at {stranded[0]}"
        )
    return tuple(ordered)


def trace_route(rows: tuple[str, ...], tile: int = 16) -> Route:
    """The path tiles as a Route in pixels, through the centre of each tile."""
    half = tile / 2.0
    waypoints = tuple(
        Vec2(tx * tile + half, ty * tile + half) for tx, ty in trace_tiles(rows)
    )
    return Route.from_waypoints(waypoints)


def _find_all(rows: tuple[str, ...], char: str) -> list[tuple[int, int]]:
    return [
        (x, y) for y, row in enumerate(rows) for x, cell in enumerate(row) if cell == char
    ]


def _path_neighbours(cell: tuple[int, int], path_cells: set[tuple[int, int]]):
    cx, cy = cell
    for dx, dy in NEIGHBOURS:
        candidate = (cx + dx, cy + dy)
        if candidate in path_cells:
            yield candidate


def _walk(
    start: tuple[int, int], goal: tuple[int, int], path_cells: set[tuple[int, int]]
) -> list[tuple[int, int]]:
    """Follow the corridor from start to goal.

    Safe only because the degree check above already proved the corridor is a
    simple chain -- with every interior cell at degree 2, "the neighbour I did
    not just come from" is unique and there is nothing to choose between.
    """
    ordered = [start]
    previous: tuple[int, int] | None = None
    current = start

    while current != goal:
        step = next(
            (n for n in _path_neighbours(current, path_cells) if n != previous), None
        )
        if step is None:
            raise RouteError(f"the path dead-ends at {current} before reaching the goal")
        previous, current = current, step
        ordered.append(current)

        # Cannot loop forever given the degree check, but a corrupted call site
        # should fail loudly rather than hang the game.
        if len(ordered) > len(path_cells) + 1:
            raise RouteError("the path loops back on itself")

    return ordered
