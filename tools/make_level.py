"""Writes `levels/map1..4.json` and `levels/campaign.json`.

Maps are generated from a short description rather than drawn by hand or in an
editor. An editor is roughly half a project on its own; a script that turns
"start here, turn there, end there" into a validated grid is the honest trade
for four maps.

A map spec is a route as a list of corner tiles, a handful of decorative rocks,
and a wave list. **Plots are placed automatically** -- every grass tile touching
the route, thinned by a stride -- because hand-listing thirty coordinates per
map is exactly the sort of thing that produces a tower plot in the middle of a
field, and because it makes "more route means more plots" true by construction
rather than by remembering.

Everything written here goes through `Level.problems()` before it is saved, so a
map with a branching route or a wave naming a creep that does not exist fails
this tool rather than the game.

    python tools/make_level.py
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from tower_defense_core import config  # noqa: E402
from tower_defense_core.core.campaign import Campaign  # noqa: E402
from tower_defense_core.core.level import (  # noqa: E402
    GRASS,
    PLOT,
    ROCK,
    Level,
    Wave,
    WaveSpec,
)
from tower_defense_core.core.path import GOAL, PATH, SPAWN  # noqa: E402
from tower_defense_core.core import campaign_io, level_io  # noqa: E402
from tower_defense_core.game.creeps import load_creeps  # noqa: E402
from tower_defense_core.game.towers import load_towers  # noqa: E402

COLS = 30
ROWS = 13


class MapSpec(NamedTuple):
    name: str
    filename: str
    #: Corner tiles of the route, in order. Consecutive corners must share a row
    #: or a column -- the carver draws straight segments and nothing else.
    corners: tuple[tuple[int, int], ...]
    waves: tuple[Wave, ...]
    #: Keep every Nth eligible plot tile. Higher means a sparser board and a
    #: harder map, and it is the first dial to reach for when a map is too easy.
    plot_stride: int = 2
    #: Decorative (x, y, w, h) blocks of rock. Cosmetic only -- they never touch
    #: the route, and the carver checks that they do not.
    rocks: tuple[tuple[int, int, int, int], ...] = ()
    starting_gold: int = 70
    starting_lives: int = 20


def group(creep: str, count: int, spacing: int, lead_in: int = 0) -> WaveSpec:
    return WaveSpec(creep_id=creep, count=count, spacing=spacing, lead_in=lead_in)


def wave(*groups: WaveSpec, bounty: int) -> Wave:
    return Wave(groups=groups, bounty=bounty)


# --- the four maps -------------------------------------------------------------
# Each is one idea. Map 1 teaches, map 2 stretches the economy, map 3 crowds the
# board, map 4 asks for everything at once and then sends the warlord.

MAP1 = MapSpec(
    name="Green Lane",
    filename="map1.json",
    # Two gentle bends. Short route, generous plots: this map exists to teach
    # that armour is a thing and that arrows alone stop working.
    corners=((0, 6), (8, 6), (8, 3), (20, 3), (20, 9), (29, 9)),
    plot_stride=3,
    rocks=((2, 1, 3, 2), (25, 4, 3, 3)),
    starting_gold=105,
    starting_lives=20,
    waves=(
        wave(group("grunt", 5, 45), bounty=14),
        wave(group("grunt", 7, 38), bounty=15),
        wave(group("runner", 8, 26), bounty=16),
        wave(group("grunt", 6, 36), group("runner", 5, 24, lead_in=90), bounty=18),
        wave(group("swarm", 14, 14), bounty=20),
        # First brute. Everything built so far bounces off it, which is the
        # lesson the whole map is arranged to deliver.
        wave(group("grunt", 6, 34), group("brute", 1, 60, lead_in=150), bounty=24),
        wave(group("runner", 10, 20), group("brute", 2, 90, lead_in=120), bounty=26),
        wave(group("swarm", 18, 11), group("brute", 2, 80, lead_in=100), bounty=34),
    ),
)

MAP2 = MapSpec(
    name="The Long Way",
    filename="map2.json",
    # A three-leg serpentine: a long route with a thin board. Towers cover more
    # of the path here, and there is less room to put them.
    corners=((0, 2), (25, 2), (25, 6), (4, 6), (4, 10), (29, 10)),
    plot_stride=3,
    rocks=((27, 0, 2, 2), (0, 4, 2, 2), (14, 8, 4, 1)),
    # Gold rises with each map because gold does *not* carry between them, so
    # every map opens cold -- no towers, whatever is in the purse. Without the
    # rise, map 4's opening wave is fought with map 1's economy and the first
    # two waves are a guaranteed leak rather than a decision.
    starting_gold=110,
    starting_lives=20,
    waves=(
        wave(group("grunt", 6, 42), bounty=16),
        wave(group("runner", 9, 28), bounty=18),
        wave(group("swarm", 20, 11), bounty=20),
        # First warded. Punishes a board that answered the runners with frost
        # and nothing else.
        wave(group("warded", 4, 60), group("grunt", 6, 34, lead_in=90), bounty=24),
        wave(group("brute", 3, 80), group("runner", 10, 20, lead_in=60), bounty=28),
        wave(group("swarm", 24, 9), group("warded", 4, 55, lead_in=140), bounty=30),
        wave(group("grunt", 10, 28), group("brute", 3, 70, lead_in=110), bounty=32),
        wave(group("warded", 6, 45), group("runner", 14, 16, lead_in=80), bounty=36),
        wave(group("brute", 4, 65), group("swarm", 22, 9, lead_in=100), bounty=44),
    ),
)

MAP3 = MapSpec(
    name="Switchback",
    filename="map3.json",
    # Four parallel legs. The longest route in the campaign, so a well-placed
    # tower covers three lanes at once -- and a badly placed one covers half of
    # the one it is standing next to.
    corners=(
        (0, 1),
        (27, 1),
        (27, 4),
        (2, 4),
        (2, 7),
        (27, 7),
        (27, 10),
        (0, 10),
    ),
    plot_stride=6,
    rocks=((10, 11, 6, 1),),
    starting_gold=130,
    starting_lives=20,
    waves=(
        wave(group("grunt", 8, 38), bounty=18),
        wave(group("runner", 14, 18), bounty=20),
        wave(group("brute", 3, 75), group("grunt", 8, 30, lead_in=80), bounty=26),
        wave(group("swarm", 26, 9), bounty=26),
        wave(group("warded", 6, 48), group("runner", 12, 17, lead_in=70), bounty=30),
        wave(group("brute", 5, 60), bounty=34),
        wave(group("swarm", 28, 8), group("warded", 6, 44, lead_in=120), bounty=38),
        wave(group("grunt", 14, 22), group("brute", 4, 60, lead_in=90), bounty=40),
        wave(group("runner", 18, 14), group("warded", 8, 38, lead_in=90), bounty=44),
        wave(group("brute", 6, 55), group("swarm", 26, 8, lead_in=110), bounty=56),
    ),
)

MAP4 = MapSpec(
    name="The Warden's Road",
    filename="map4.json",
    # Everything at once, then the warlord. The route runs the full height of
    # the board so no single corner can hold it.
    corners=(
        (0, 11),
        (3, 11),
        (3, 1),
        (26, 1),
        (26, 5),
        (7, 5),
        (7, 8),
        (29, 8),
    ),
    plot_stride=4,
    rocks=((12, 11, 8, 1), (16, 3, 6, 1)),
    starting_gold=160,
    starting_lives=20,
    waves=(
        wave(group("grunt", 8, 36), bounty=20),
        wave(group("runner", 12, 22), bounty=22),
        wave(group("brute", 4, 65), group("swarm", 20, 10, lead_in=80), bounty=30),
        wave(group("warded", 8, 40), bounty=32),
        wave(group("swarm", 30, 8), group("brute", 4, 60, lead_in=100), bounty=38),
        wave(group("runner", 20, 13), group("warded", 8, 36, lead_in=80), bounty=42),
        wave(group("brute", 7, 50), group("grunt", 14, 22, lead_in=80), bounty=48),
        wave(group("swarm", 32, 7), group("warded", 10, 32, lead_in=100), bounty=52),
        wave(group("brute", 8, 45), group("runner", 20, 12, lead_in=90), bounty=60),
        # The warlord, with an escort that arrives first so the board is already
        # busy when it walks in.
        wave(
            group("swarm", 20, 9),
            group("brute", 4, 55, lead_in=60),
            group("warlord", 1, 60, lead_in=180),
            bounty=100,
        ),
    ),
)

SPECS = (MAP1, MAP2, MAP3, MAP4)
HEAL_PER_MAP = 3


# --- carving -------------------------------------------------------------------
class CarveError(ValueError):
    """A map description that cannot be turned into a grid."""


def carve(spec: MapSpec) -> tuple[str, ...]:
    """Turn a spec into a grid of characters."""
    grid = [[GRASS for _ in range(COLS)] for _ in range(ROWS)]

    # A rock border. `Level.char_at` already treats off-map as rock, so this is
    # for the look of it -- but it also means an author can see the playfield
    # edge in the JSON.
    for x in range(COLS):
        grid[0][x] = ROCK
        grid[ROWS - 1][x] = ROCK
    for y in range(ROWS):
        grid[y][0] = ROCK
        grid[y][COLS - 1] = ROCK

    for x, y, width, height in spec.rocks:
        for ry in range(y, min(y + height, ROWS)):
            for rx in range(x, min(x + width, COLS)):
                grid[ry][rx] = ROCK

    route_tiles = _route_tiles(spec.corners)
    for x, y in route_tiles:
        grid[y][x] = PATH

    start_x, start_y = route_tiles[0]
    goal_x, goal_y = route_tiles[-1]
    grid[start_y][start_x] = SPAWN
    grid[goal_y][goal_x] = GOAL

    _place_plots(grid, route_tiles, spec.plot_stride)
    return tuple("".join(row) for row in grid)


def _route_tiles(corners: tuple[tuple[int, int], ...]) -> list[tuple[int, int]]:
    """Every tile on the route, in order, with no duplicates at the corners."""
    if len(corners) < 2:
        raise CarveError("a route needs at least two corners")

    tiles: list[tuple[int, int]] = [corners[0]]
    for (x1, y1), (x2, y2) in zip(corners, corners[1:]):
        if x1 != x2 and y1 != y2:
            raise CarveError(
                f"({x1}, {y1}) -> ({x2}, {y2}) is diagonal; corners must share a row or a column"
            )
        step_x = (x2 > x1) - (x2 < x1)
        step_y = (y2 > y1) - (y2 < y1)
        x, y = x1, y1
        while (x, y) != (x2, y2):
            x += step_x
            y += step_y
            if not (0 <= x < COLS and 0 <= y < ROWS):
                raise CarveError(f"the route leaves the map at ({x}, {y})")
            tiles.append((x, y))

    if len(set(tiles)) != len(tiles):
        # A route that crosses itself has a degree-4 tile in it, which the
        # tracer would refuse anyway -- but saying so here names the map.
        raise CarveError("the route crosses or doubles back over itself")
    return tiles


#: Which neighbour to prefer when placing a plot, alternating between two
#: orderings. Without the alternation every plot lands on the same flank of a
#: straight run -- a solid wall of towers down one side, which both looks wrong
#: and plays wrong, because half the route is then permanently the far side.
_SIDE_PREFERENCE = (
    ((0, -1), (0, 1), (-1, 0), (1, 0)),
    ((0, 1), (0, -1), (1, 0), (-1, 0)),
)


def _place_plots(grid: list[list[str]], route: list[tuple[int, int]], stride: int) -> None:
    """Line the route with build plots, one every `stride` tiles of route.

    Spacing by *route distance* rather than by counting candidate tiles is what
    makes the plots evenly distributed along the path: a stride of 4 means one
    plot per four tiles walked, on every map, whatever shape the route is.
    """
    placed = 0
    for step, (x, y) in enumerate(route):
        if step % stride != 0:
            continue
        for dx, dy in _SIDE_PREFERENCE[placed % 2]:
            tx, ty = x + dx, y + dy
            if 0 < tx < COLS - 1 and 0 < ty < ROWS - 1 and grid[ty][tx] == GRASS:
                grid[ty][tx] = PLOT
                placed += 1
                break


def build(spec: MapSpec) -> Level:
    return Level(
        name=spec.name,
        rows=carve(spec),
        waves=spec.waves,
        starting_gold=spec.starting_gold,
        starting_lives=spec.starting_lives,
        tile=config.TILE,
    )


def _opening_purse_problems(level: Level, tower_types: dict) -> list[str]:
    """Every map must open able to afford two towers, whichever is bought first.

    Gold does not carry between maps, so every map starts cold. A purse that
    covers only the dearest tower means a player who opens with one faces wave
    1 with a single turret and a guaranteed leak -- and the leak is a
    consequence of the *price list*, not of anything they did wrong.

    This was found by the balance tool, not by reasoning: one reference seed in
    eight opened map 1 with a lone tesla and bled eleven lives for it. Encoded
    here so a future rebalance of tower costs cannot quietly reintroduce it.
    """
    costs = sorted(tower_type.build_cost for tower_type in tower_types.values())
    if len(costs) < 2:
        return []
    needed = costs[-1] + costs[0]
    if level.starting_gold < needed:
        return [
            f"opens with {level.starting_gold} gold, but the dearest tower "
            f"({costs[-1]}) plus the cheapest ({costs[0]}) costs {needed} -- "
            "a player who buys the expensive one first faces wave 1 alone"
        ]
    return []


# --- writing --------------------------------------------------------------------
def main() -> int:
    if COLS > config.MAX_MAP_COLS or ROWS > config.MAX_MAP_ROWS:
        print(
            f"a {COLS}x{ROWS} map does not fit the {config.MAX_MAP_COLS}x"
            f"{config.MAX_MAP_ROWS} viewport",
            file=sys.stderr,
        )
        return 1

    known_creeps = frozenset(load_creeps(config.CREEPS_DATA))
    tower_types = load_towers(config.TOWERS_DATA)

    levels = []
    for spec in SPECS:
        try:
            level = build(spec)
        except CarveError as exc:
            print(f"{spec.filename}: {exc}", file=sys.stderr)
            return 1

        problems = level.problems(known_creeps)
        problems.extend(_opening_purse_problems(level, tower_types))
        if problems:
            # Refuse to write rather than write something the game will refuse
            # to load. A bad map caught here names the spec; caught at startup
            # it names a file nobody edited by hand.
            print(f"{spec.filename} is not playable:", file=sys.stderr)
            for problem in problems:
                print(f"  - {problem}", file=sys.stderr)
            return 1
        levels.append(level)

    campaign = Campaign(maps=tuple(levels), heal_per_map=HEAL_PER_MAP)
    for spec, level in zip(SPECS, levels):
        level_io.save(level, config.LEVELS_DIR / spec.filename)

    campaign_io.save(
        campaign,
        config.LEVELS_DIR / "campaign.json",
        [spec.filename for spec in SPECS],
    )

    for spec, level in zip(SPECS, levels):
        route = level.route()
        print(
            f"{spec.filename:12s} {level.name:20s} "
            f"{len(level.waves):2d} waves  "
            f"{len(level.plots()):3d} plots  "
            f"route {route.length:6.0f}px  "
            f"{sum(w.creep_count for w in level.waves):3d} creeps"
        )
    print(f"campaign.json  {len(levels)} maps, heal {HEAL_PER_MAP}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

