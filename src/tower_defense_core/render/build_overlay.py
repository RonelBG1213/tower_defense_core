"""What the board looks like while you are deciding where to put something.

Three jobs, and they are all about answering a question before the player has to
ask it:

* **the ghost** -- where the tower would go, and whether it would be allowed;
* **the range ring** -- how much of the path it would actually cover, which is
  the only number that matters when placing and the hardest one to eyeball;
* **the inspector** -- what an existing tower is, what each of its three tracks
  would cost to take one level further, and what it returns if sold.

Legality is not decided here. It is asked of `game/economy.py`, the same
function the sim uses, so the ghost can never say yes to something the sim would
then refuse.

The inspector's three upgrade rows are clickable, so their rectangles are worked
out by `track_rows` and used by *both* the drawing and the hit-testing in
`scenes/play.py` -- the same arrangement `hud.card_rects` uses, and for the same
reason: a panel whose buttons are drawn in one place and clicked in another
drifts apart the first time a line is added to it.
"""

from __future__ import annotations

import pygame

from .. import config
from ..game import economy
from ..game.towers import TRACK_LABELS, TRACKS, Tower, TowerType
from ..game.world import World
from .camera import Camera
from .renderer import text

#: The panel. Wide enough for "[D] damage" and a three-digit price on one line.
PANEL_W = 104
LINE_H = 9
PANEL_PAD = 4

#: Lines above the three upgrade rows: what it is, what it does, what it aims
#: at. Fixed, so a row's y offset is arithmetic rather than a running total --
#: which is what lets the hit-testing agree with the drawing by construction.
HEADER_LINES = 3
#: Header, three tracks, sell.
PANEL_LINES = HEADER_LINES + len(TRACKS) + 1
PANEL_H = PANEL_PAD * 2 + LINE_H * PANEL_LINES

#: Which key buys which track. Shown on the row and bound in `scenes/play.py`.
TRACK_KEYS = {"damage": "D", "speed": "F", "spread": "G"}


def draw_ghost(
    surface: pygame.Surface,
    world: World,
    camera: Camera,
    tile: tuple[int, int],
    tower_type: TowerType,
) -> None:
    """The tower-to-be, tinted by whether it may be built there."""
    refusal = economy.check_build(
        world.level, world.towers_by_tile, world.gold, tile, tower_type, tower_type.id
    )
    allowed = refusal is None
    colour = config.BUILD_OK if allowed else config.BUILD_NO

    x, y = camera.tile_to_screen(*tile)
    pygame.draw.rect(surface, colour, (x, y, config.TILE, config.TILE), width=1)

    if allowed:
        # The ring only appears when the placement is legal. Drawing coverage
        # for a plot you cannot build on invites planning around a tower that
        # will never exist.
        _draw_range_ring(surface, camera, world, tile, tower_type.base.range, colour)
    else:
        text(
            surface,
            refusal,
            config.INTERNAL_W // 2,
            config.INTERNAL_H - config.PALETTE_H - 12,
            config.BAD,
            size=13,
            centred=True,
        )


def panel_origin(tile_x: int, tile_y: int) -> tuple[int, int]:
    """Top-left of the inspector panel for a tower drawn at this screen point.

    Flips to the other side of the cursor near an edge, so the panel is never
    half off the screen at exactly the moment it is being read.
    """
    box_x = tile_x + config.TILE + 2
    if box_x + PANEL_W > config.INTERNAL_W:
        box_x = tile_x - PANEL_W - 2
    box_y = min(tile_y, config.INTERNAL_H - config.PALETTE_H - PANEL_H - 2)
    return (box_x, box_y)


def track_rows(camera: Camera, tile: tuple[int, int]) -> dict[str, pygame.Rect]:
    """Where each upgrade row is on screen, for drawing and for clicking.

    Returned for every track whether or not this tower sells one: a row that is
    drawn is a row that can be clicked, and a click on a track a tower does not
    have gets the same spoken refusal from `economy.check_upgrade` that the key
    would. Silence would read as a broken button.
    """
    x, y = camera.tile_to_screen(*tile)
    box_x, box_y = panel_origin(x, y)
    return {
        track: pygame.Rect(
            box_x + 1,
            box_y + PANEL_PAD + (HEADER_LINES + index) * LINE_H - 1,
            PANEL_W - 2,
            LINE_H,
        )
        for index, track in enumerate(TRACKS)
    }


def draw_inspector(
    surface: pygame.Surface, world: World, camera: Camera, tile: tuple[int, int]
) -> None:
    """Range, what it currently is, and the price of each of its three tracks."""
    tower = world.tower_at(tile)
    if tower is None:
        return

    _draw_range_ring(surface, camera, world, tile, tower.range, config.ACCENT)

    x, y = camera.tile_to_screen(*tile)
    pygame.draw.rect(surface, config.ACCENT, (x, y, config.TILE, config.TILE), width=1)

    box_x, box_y = panel_origin(x, y)
    panel = pygame.Surface((PANEL_W, PANEL_H), pygame.SRCALPHA)
    panel.fill((14, 15, 20, 225))
    surface.blit(panel, (box_x, box_y))
    pygame.draw.rect(surface, config.GREY, (box_x, box_y, PANEL_W, PANEL_H), width=1)

    def line_y(index: int) -> int:
        return box_y + PANEL_PAD + index * LINE_H

    level = f"  lvl {tower.total_level}" if tower.total_level else ""
    text(surface, f"{tower.type.name}{level}", box_x + 4, line_y(0), config.WHITE, 12)
    text(surface, _what_it_does(tower), box_x + 4, line_y(1), config.GREY, 12)
    text(
        surface,
        f"aim {tower.target_policy}  [T]",
        box_x + 4,
        line_y(2),
        config.GREY,
        12,
    )

    rows = track_rows(camera, tile)
    for track in TRACKS:
        _draw_track_row(surface, rows[track], tower, track, world.gold)

    text(
        surface,
        f"[S] sell +{tower.refund}",
        box_x + 4,
        line_y(PANEL_LINES - 1),
        config.GOLD,
        12,
    )


def _what_it_does(tower: Tower) -> str:
    """One line of the numbers a placement is judged on.

    Shots only when there is more than one, and the slow or the wound only when
    the tower has one -- a line that lists every stat every tower could have is
    a line nobody reads.
    """
    stats = tower.stats
    parts = [f"dmg {stats.damage}", f"rng {int(stats.range)}"]
    if stats.shots > 1:
        parts.append(f"x{stats.shots}")
    if stats.poisons:
        parts.append(f"psn {stats.poison_damage}")
    elif stats.slows:
        parts.append(f"slow {int((1 - stats.slow_factor) * 100)}%")
    elif stats.splash > 0:
        parts.append(f"aoe {int(stats.splash)}")
    return " ".join(parts)


def _draw_track_row(
    surface: pygame.Surface,
    rect: pygame.Rect,
    tower: Tower,
    track: str,
    gold: int,
) -> None:
    """One buyable line: key, what it improves, and what the next level costs."""
    cost = tower.upgrade_cost(track)
    label = f"[{TRACK_KEYS[track]}] {TRACK_LABELS[track]}"

    if cost is None:
        # Maxed and never-sold read differently on purpose: one is an
        # achievement and the other is what this tower is.
        right = "max" if tower.type.levels_on(track) else "--"
        colour = config.GREY
    else:
        right = str(cost)
        colour = config.WHITE if gold >= cost else config.GREY

    text(surface, label, rect.x + 3, rect.y + 1, colour, 12)
    text(
        surface,
        right,
        rect.right - 4 - len(right) * 5,
        rect.y + 1,
        config.GOLD if cost is not None and gold >= cost else config.GREY,
        12,
    )
    pips = tower.level(track)
    for pip in range(pips):
        surface.fill(config.ACCENT, (rect.x + 52 + pip * 4, rect.y + 3, 2, 3))


def _draw_range_ring(
    surface: pygame.Surface,
    camera: Camera,
    world: World,
    tile: tuple[int, int],
    radius: float,
    colour: tuple[int, int, int],
) -> None:
    """The coverage circle, plus the stretch of path it actually covers.

    The highlighted path is the part that matters. A big circle over a field
    looks impressive and kills nothing; this shows how much *route* is inside
    it, which is the number a placement is really being judged on.
    """
    centre = world.level.tile_center(*tile)
    cx, cy = camera.to_screen(centre)
    pygame.draw.circle(surface, colour, (cx, cy), int(radius), width=1)

    route = world.route
    # Sampled every 4px rather than solved analytically: the route is a polyline
    # with corners in it, and 4px is under a third of a tile -- fine enough that
    # the highlight reads as continuous and cheap enough to redraw every frame.
    step = 4.0
    distance = 0.0
    while distance <= route.length:
        point = route.point_at(distance)
        if centre.distance_sq_to(point) <= radius * radius:
            px, py = camera.to_screen(point)
            surface.fill(colour, (px - 1, py - 1, 2, 2))
        distance += step
