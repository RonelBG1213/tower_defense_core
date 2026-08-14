"""Writes `levels/stage01..20.json` and `levels/campaign.json`.

Maps are generated from a short description rather than drawn by hand or in an
editor. An editor is roughly half a project on its own; a script that turns
"start here, turn there, end there" into a validated grid is the honest trade
for twenty stages.

A stage is **a route and a difficulty number**. The route is a list of corner
tiles and a plot stride, hand-authored because the shape of the road is the
stage's identity. The waves are not: they come out of `stage_waves`, which is a
curve rather than a list.

That split is the important decision in this file, and it is worth stating why.
Twenty stages of hand-written waves is roughly two hundred numbers, and nobody
can keep two hundred numbers consistent across a rebalance -- the twelfth stage
quietly ends up easier than the eighth, and the only way to find out is to play
it. A curve makes the *shape* of the campaign the thing being designed: a
creep's numbers grow from the stage it first appears, waves get denser as the
campaign goes on, and re-tuning all twenty stages means changing one constant
and re-running `tools/balance.py`.

**Plots are placed automatically** -- every grass tile touching the route,
thinned by a stride -- because hand-listing thirty coordinates per stage is
exactly the sort of thing that produces a tower plot in the middle of a field,
and because it makes "more route means more plots" true by construction rather
than by remembering.

Everything written here goes through `Level.problems()` before it is saved, so a
stage with a branching route or a wave naming a creep that does not exist fails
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


class StageSpec(NamedTuple):
    """A stage's *shape*. Its waves come from `stage_waves`, its purse from
    `stage_gold` -- both functions of the stage number, so the difficulty curve
    lives in one place rather than being re-decided twenty times."""

    name: str
    #: Corner tiles of the route, in order. Consecutive corners must share a row
    #: or a column -- the carver draws straight segments and nothing else.
    corners: tuple[tuple[int, int], ...]
    #: Keep every Nth eligible plot tile. Higher means a sparser board and a
    #: harder stage, and it is the first dial to reach for when one is too easy.
    plot_stride: int = 3
    #: Decorative (x, y, w, h) blocks of rock. Cosmetic only.
    rocks: tuple[tuple[int, int, int, int], ...] = ()


def group(creep: str, count: int, spacing: int, lead_in: int = 0) -> WaveSpec:
    return WaveSpec(creep_id=creep, count=count, spacing=spacing, lead_in=lead_in)


def wave(*groups: WaveSpec, bounty: int) -> Wave:
    return Wave(groups=groups, bounty=bounty)


# --- the twenty stages ---------------------------------------------------------
# Four acts of five. Stages 1-5 teach, 6-10 stretch the economy and end on the
# first warlord, 11-15 crowd the board, 16-20 ask for everything at once. Only
# the shape is written here; the waves are `stage_waves` and the purse is
# `stage_gold`.
#
# Two geometric rules the carver cannot check for you: two parallel legs of a
# route must be at least two tiles apart, or they touch and the tracer refuses
# the branch; and a route may not cross itself at all.

STAGES = (
    # --- act one: teaching ---------------------------------------------------
    StageSpec(
        "Green Lane",
        # One bend and a generous board. Everything here dies to arrows, which
        # is the point: it is the last stage where that is true.
        corners=((0, 6), (12, 6), (12, 9), (29, 9)),
        plot_stride=3,
        rocks=((2, 1, 3, 2), (24, 2, 4, 2)),
    ),
    StageSpec(
        "Two Fields",
        corners=((0, 3), (20, 3), (20, 9), (29, 9)),
        plot_stride=3,
        rocks=((3, 7, 5, 2), (25, 1, 3, 2)),
    ),
    StageSpec(
        "The Dogleg",
        # First swarm. A single-target board drowns; this is where the cannon
        # stops being a luxury.
        corners=((0, 10), (8, 10), (8, 3), (22, 3), (22, 9), (29, 9)),
        plot_stride=3,
        rocks=((1, 1, 4, 2), (25, 6, 3, 2)),
    ),
    StageSpec(
        "Old Quarry",
        # First brute. Arrows bounce, and the answer is pierce or poison rather
        # than more arrows.
        corners=((0, 6), (5, 6), (5, 1), (24, 1), (24, 11), (29, 11)),
        plot_stride=3,
        rocks=((10, 8, 6, 2), (18, 4, 3, 2)),
    ),
    StageSpec(
        "The Long Way",
        corners=((0, 2), (25, 2), (25, 7), (6, 7), (6, 10), (29, 10)),
        plot_stride=4,
        rocks=((27, 4, 2, 2), (1, 4, 3, 2)),
    ),
    # --- act two: the economy stretches --------------------------------------
    StageSpec(
        "Warded Pass",
        # First warded. A board that answered the runners with ice and nothing
        # else meets the counter to its counter.
        corners=((0, 1), (27, 1), (27, 5), (3, 5), (3, 9), (29, 9)),
        plot_stride=4,
        rocks=((14, 11, 6, 1),),
    ),
    StageSpec(
        "Broken Steps",
        corners=((0, 11), (4, 11), (4, 2), (15, 2), (15, 10), (26, 10), (26, 4), (29, 4)),
        plot_stride=4,
        rocks=((8, 6, 4, 2),),
    ),
    StageSpec(
        "The Anvil",
        corners=((0, 8), (10, 8), (10, 2), (20, 2), (20, 10), (29, 10)),
        plot_stride=4,
        rocks=((2, 1, 5, 2), (24, 4, 4, 3)),
    ),
    StageSpec(
        "Three Combs",
        corners=(
            (0, 2), (6, 2), (6, 10), (14, 10), (14, 2), (22, 2), (22, 10), (29, 10),
        ),
        plot_stride=5,
        rocks=((9, 5, 3, 2), (17, 5, 3, 2)),
    ),
    StageSpec(
        "The First Warlord",
        # The boss stage of act two, on the longest road so far. It shields
        # every 300 ticks and starts on cooldown, so the fight opens with a
        # window you can hurt it in.
        corners=((0, 11), (3, 11), (3, 1), (26, 1), (26, 5), (7, 5), (7, 8), (29, 8)),
        plot_stride=4,
        rocks=((12, 11, 8, 1), (16, 3, 6, 1)),
    ),
    # --- act three: the board crowds -----------------------------------------
    StageSpec(
        "Low Road",
        corners=((0, 4), (24, 4), (24, 8), (4, 8), (4, 11), (29, 11)),
        plot_stride=5,
        rocks=((10, 1, 8, 2),),
    ),
    StageSpec(
        "Four Terraces",
        corners=(
            (0, 1), (20, 1), (20, 4), (2, 4), (2, 7), (22, 7), (22, 10), (29, 10),
        ),
        plot_stride=5,
        rocks=((25, 1, 3, 2),),
    ),
    StageSpec(
        "The Coil",
        # Spawn and goal on the same edge, three tiles apart. A tower by the
        # gate covers the first leg and the last one, and nothing in between.
        corners=(
            (0, 10), (26, 10), (26, 7), (2, 7), (2, 4), (28, 4), (28, 1), (0, 1),
        ),
        plot_stride=6,
        rocks=((12, 12, 6, 1),),
    ),
    StageSpec(
        "Narrow Water",
        corners=((0, 2), (12, 2), (12, 6), (2, 6), (2, 10), (29, 10)),
        plot_stride=5,
        rocks=((18, 4, 6, 3), (25, 8, 3, 2)),
    ),
    StageSpec(
        "Switchback",
        # Act three's boss, on four parallel legs: a well-placed tower covers
        # three of them at once, and a badly placed one covers half of one.
        corners=(
            (0, 1), (24, 1), (24, 4), (4, 4), (4, 7), (24, 7), (24, 10), (0, 10),
        ),
        plot_stride=6,
        rocks=((27, 5, 2, 3),),
    ),
    # --- act four: everything at once ----------------------------------------
    StageSpec(
        "The Combs Again",
        corners=(
            (0, 9), (6, 9), (6, 3), (14, 3), (14, 9), (22, 9), (22, 3), (29, 3),
        ),
        plot_stride=6,
        rocks=((10, 11, 4, 1), (17, 6, 4, 2)),
    ),
    StageSpec(
        "The Long Field",
        corners=((0, 2), (27, 2), (27, 6), (1, 6), (1, 10), (29, 10)),
        plot_stride=6,
        rocks=((8, 8, 6, 1),),
    ),
    StageSpec(
        "Five Gates",
        corners=(
            (0, 11), (2, 11), (2, 2), (10, 2), (10, 9), (18, 9), (18, 2),
            (26, 2), (26, 9), (29, 9),
        ),
        plot_stride=6,
        rocks=((5, 5, 3, 2), (13, 5, 3, 2)),
    ),
    StageSpec(
        "The Last Mile",
        # The longest road in the campaign, and the sparsest board on it.
        corners=(
            (0, 1), (28, 1), (28, 4), (2, 4), (2, 7), (28, 7), (28, 10), (0, 10),
        ),
        plot_stride=6,
        rocks=((13, 12, 6, 1),),
    ),
    StageSpec(
        "The Warden's Road",
        # Two warlords behind an escort that arrives first, so the board is
        # already busy when the first of them walks in.
        corners=(
            (0, 11), (3, 11), (3, 1), (26, 1), (26, 4), (7, 4), (7, 7),
            (24, 7), (24, 10), (29, 10),
        ),
        plot_stride=6,
        rocks=((11, 12, 8, 1), (15, 2, 8, 1)),
    ),
)

#: What walks, when it starts walking, and how fast its numbers grow after that.
#: (creep, first stage, count at that stage, spacing at that stage, growth per
#: stage). Growth compounds from the stage a creep *arrives*, so a creep is a
#: threat for the whole campaign rather than for the two stages after it is
#: introduced -- twelve grunts at stage 15 is the same idea as five at stage 1.
BESTIARY = (
    ("grunt", 1, 5, 42, 0.10),
    ("runner", 1, 7, 26, 0.10),
    ("swarm", 3, 13, 13, 0.09),
    ("brute", 4, 2, 78, 0.12),
    ("warded", 6, 4, 55, 0.10),
)

#: Stages whose last wave carries a warlord, and how many. One at the end of
#: each of the last three acts, so the campaign has a shape you can feel rather
#: than one long climb with a boss stapled to the top.
WARLORD_STAGES = {10: 1, 15: 1, 20: 2}

#: Waves in a stage: six at the start, one more every third stage, twelve at
#: the end. More waves is more time on a board, which is a gentler dial than
#: more creeps per wave -- and gentler dials are what a twenty-stage curve needs.
def waves_in_stage(stage: int) -> int:
    return 6 + min(6, stage // 3)


def stage_gold(stage: int) -> int:
    """The purse a stage opens with. Gold does not carry, so this is the whole
    economy of a stage -- and it must always cover the dearest tower plus two of
    the cheapest, which `_opening_purse_problems` enforces after the fact.

    The base is set by that rule and not by taste: at 120 the reference bot
    still lost campaigns outright on the stages where its shopping list happened
    to reach the chaos tower, because a purse that buys a chaos and one arrow
    buys a board that cannot hold a wave.
    """
    return 135 + 7 * (stage - 1)


def _unlocked(stage: int) -> list[tuple[str, int, int, int, float]]:
    return [entry for entry in BESTIARY if entry[1] <= stage]


def _count(entry, stage: int, scale: float = 1.0) -> int:
    _creep, first, base, _spacing, growth = entry
    return max(1, round(base * (1 + growth * (stage - first)) * scale))


def _spacing(entry, stage: int) -> int:
    """Tightens as the campaign goes on, down to a floor of 60% of where it
    started. Spacing is the dial that decides whether a wave arrives as a queue
    or as a crowd, and a crowd of runners is a different question from a queue
    of them even at the same count."""
    _creep, first, _base, spacing, _growth = entry
    return max(int(spacing * 0.6), spacing - (stage - first))


def stage_waves(stage: int) -> tuple[Wave, ...]:
    """The whole wave list for a stage, as a curve rather than a table.

    Each wave leads with the next creep in the roster, so the rotation covers
    everything unlocked instead of leaning on whatever was most recently added.
    From the third wave on, a second group follows the first in -- that lead-in
    is what puts brutes *behind* grunts rather than among them. The last wave of
    every stage is a deliberate finale: the hardest thing unlocked, at a quarter
    again its usual number, with a swarm underneath it.
    """
    roster = _unlocked(stage)
    total = waves_in_stage(stage)
    waves: list[Wave] = []

    for index in range(total):
        number = index + 1
        final = number == total
        bounty = 12 + 2 * stage + 2 * number

        if final:
            lead = roster[-1]
            support = next(
                (entry for entry in roster if entry[0] == "swarm"), roster[0]
            )
            groups = [group(lead[0], _count(lead, stage, 1.25), _spacing(lead, stage))]
            if support[0] != lead[0]:
                groups.append(
                    group(
                        support[0],
                        _count(support, stage),
                        _spacing(support, stage),
                        lead_in=90,
                    )
                )
            bounty += 10
        else:
            lead = roster[index % len(roster)]
            groups = [group(lead[0], _count(lead, stage), _spacing(lead, stage))]
            if number >= 3 and len(roster) > 1:
                support = roster[(index + 1 + number // 3) % len(roster)]
                if support[0] != lead[0]:
                    groups.append(
                        group(
                            support[0],
                            _count(support, stage, 0.75),
                            _spacing(support, stage),
                            lead_in=80,
                        )
                    )

        if final and stage in WARLORD_STAGES:
            groups.append(
                group("warlord", WARLORD_STAGES[stage], 90, lead_in=180)
            )
            bounty += 60

        waves.append(wave(*groups, bounty=bounty))

    return tuple(waves)


def spec_for(stage: int, shape: StageSpec) -> MapSpec:
    """One stage's shape plus the curve's answers for its number."""
    return MapSpec(
        name=shape.name,
        filename=f"stage{stage:02d}.json",
        corners=shape.corners,
        waves=stage_waves(stage),
        plot_stride=shape.plot_stride,
        rocks=shape.rocks,
        starting_gold=stage_gold(stage),
        starting_lives=STARTING_LIVES,
    )


#: Only the first stage's lives are ever read -- after that they carry. It is on
#: every stage so that `--map 12` starts with a sensible number rather than none.
STARTING_LIVES = 20

SPECS = tuple(spec_for(stage, shape) for stage, shape in enumerate(STAGES, start=1))

#: Lives handed back for clearing a stage. One rather than the three a four-map
#: campaign could afford: nineteen heals of three would refill the bar after
#: every stage, and the carry-over -- the only thing making twenty stages one
#: arc rather than twenty separate games -- would stop meaning anything.
HEAL_PER_MAP = 1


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
    """Every stage must open able to afford the dearest tower and two cheap ones.

    Gold does not carry between stages, so every stage starts cold. A purse that
    covers only the dearest tower means a player who opens with one faces wave
    1 with a single turret and a guaranteed leak -- and the leak is a
    consequence of the *price list*, not of anything they did wrong.

    This was found by the balance tool, not by reasoning. It was originally
    "the dearest plus the cheapest", and that was enough while the dearest tower
    was a 55-gold tesla. With a 78-gold chaos tower on the palette it stopped
    being enough: the reference seeds whose shopping list opened a stage with a
    chaos bought one turret and one arrow, held nothing, and lost campaigns in
    the first act. Two cheap towers behind the expensive one is the difference
    between an eccentric opening and a dead one.
    """
    costs = sorted(tower_type.build_cost for tower_type in tower_types.values())
    if len(costs) < 3:
        return []
    needed = costs[-1] + costs[0] * 2
    if level.starting_gold < needed:
        return [
            f"opens with {level.starting_gold} gold, but the dearest tower "
            f"({costs[-1]}) plus two of the cheapest ({costs[0]}) costs "
            f"{needed} -- a player who buys the expensive one first cannot "
            "put a board behind it"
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

