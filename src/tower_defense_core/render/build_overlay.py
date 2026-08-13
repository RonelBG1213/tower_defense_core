"""What the board looks like while you are deciding where to put something.

Three jobs, and they are all about answering a question before the player has to
ask it:

* **the ghost** -- where the tower would go, and whether it would be allowed;
* **the range ring** -- how much of the path it would actually cover, which is
  the only number that matters when placing and the hardest one to eyeball;
* **the inspector** -- what an existing tower is, costs to upgrade, and returns
  if sold.

Legality is not decided here. It is asked of `game/economy.py`, the same
function the sim uses, so the ghost can never say yes to something the sim would
then refuse.
"""

from __future__ import annotations

import pygame

from .. import config
from ..game import economy
from ..game.towers import TowerType
from ..game.world import World
from .camera import Camera
from .renderer import text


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
        _draw_range_ring(
            surface, camera, world, tile, tower_type.tiers[0].range, colour
        )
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


def draw_inspector(
    surface: pygame.Surface, world: World, camera: Camera, tile: tuple[int, int]
) -> None:
    """Range, tier and prices for the tower under the cursor."""
    tower = world.tower_at(tile)
    if tower is None:
        return

    _draw_range_ring(surface, camera, world, tile, tower.range, config.ACCENT)

    x, y = camera.tile_to_screen(*tile)
    pygame.draw.rect(surface, config.ACCENT, (x, y, config.TILE, config.TILE), width=1)

    lines = [
        f"{tower.type.name} T{tower.tier_index + 1}",
        f"dmg {tower.tier.damage}  rng {int(tower.range)}",
        f"aim {tower.target_policy}  [T]",
    ]
    if tower.can_upgrade:
        affordable = world.gold >= (tower.upgrade_cost or 0)
        lines.append(
            f"[U] upgrade {tower.upgrade_cost}" + ("" if affordable else " - short")
        )
    else:
        lines.append("top tier")
    lines.append(f"[S] sell +{tower.refund}")

    _draw_tooltip(surface, x, y, lines)


def _draw_tooltip(surface: pygame.Surface, x: int, y: int, lines: list[str]) -> None:
    width = 92
    height = 8 + 9 * len(lines)
    # Flip to the other side of the cursor near an edge, so the panel is never
    # half off the screen at exactly the moment it is being read.
    box_x = x + config.TILE + 2
    if box_x + width > config.INTERNAL_W:
        box_x = x - width - 2
    box_y = min(y, config.INTERNAL_H - config.PALETTE_H - height - 2)

    panel = pygame.Surface((width, height), pygame.SRCALPHA)
    panel.fill((14, 15, 20, 225))
    surface.blit(panel, (box_x, box_y))
    pygame.draw.rect(surface, config.GREY, (box_x, box_y, width, height), width=1)

    for index, line in enumerate(lines):
        colour = config.WHITE if index == 0 else config.GREY
        text(surface, line, box_x + 4, box_y + 4 + index * 9, colour, size=12)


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
