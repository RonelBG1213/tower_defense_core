"""Drawing the board: terrain, towers, creeps, shots, and the effects on top.

Draw order is the whole of the depth model here -- there is no z-buffer and
nothing sorts by y. Terrain, then shadows, then creeps, then towers, then shots,
then effects. Towers over creeps rather than under: a creep walking behind a
turret should be occluded by it, and the path never runs under a plot so the
reverse case does not arise.

Nothing in this module reads the sim's state to decide anything. It reads it to
draw it. If a question here needs answering with game rules, the answer belongs
in `game/`.
"""

from __future__ import annotations

import pygame

from .. import config
from ..core.level import GRASS, PLOT, ROCK
from ..core.path import GOAL, PATH, SPAWN
from ..core.vec2 import Vec2
from ..game.world import World
from .atlas import Atlas
from .camera import Camera
from .effects import Effects

#: Which sprite each map character draws as.
TERRAIN_SPRITES = {
    GRASS: "grass",
    ROCK: "rock",
    PLOT: "plot",
    PATH: "path",
    SPAWN: "spawn",
    GOAL: "goal",
}

#: Health bars only appear once something has been hurt. A full bar over every
#: creep in a thirty-strong swarm is noise; a partial one is information.
HEALTH_BAR_WIDTH = 12

#: Most pips a turret shows. A fully upgraded tower has eight levels on it, and
#: eight dots three pixels apart is nineteen pixels under a sixteen-pixel
#: sprite -- a smear rather than a count.
MAX_PIPS = 5


class Renderer:
    def __init__(self, atlas: Atlas) -> None:
        self.atlas = atlas
        #: The terrain never changes during a map, so it is painted once into
        #: its own surface and blitted whole. Thirty by thirteen cells is 390
        #: blits a frame otherwise, for a picture that is identical every time.
        self._terrain: pygame.Surface | None = None
        self._terrain_for: tuple[str, int] | None = None

    # --- terrain -------------------------------------------------------------
    def terrain_surface(self, world: World) -> pygame.Surface:
        key = (world.level.name, id(world.level))
        if self._terrain is not None and self._terrain_for == key:
            return self._terrain

        level = world.level
        width, height = level.pixel_size
        surface = pygame.Surface((width, height), pygame.SRCALPHA)
        for ty in range(level.height):
            for tx in range(level.width):
                name = TERRAIN_SPRITES.get(level.char_at(tx, ty), "grass")
                surface.blit(self.atlas[name], (tx * level.tile, ty * level.tile))

        self._terrain = surface
        self._terrain_for = key
        return surface

    # --- the board -----------------------------------------------------------
    def draw_world(
        self,
        surface: pygame.Surface,
        world: World,
        camera: Camera,
        effects: Effects,
    ) -> None:
        surface.blit(self.terrain_surface(world), camera.tile_to_screen(0, 0))

        for creep in world.creeps:
            self._draw_shadow(surface, camera, creep.world_pos)
        for creep in world.creeps:
            self._draw_creep(surface, camera, creep)
        for tower in world.towers:
            self._draw_tower(surface, camera, tower)
        for shot in world.projectiles:
            self._draw_projectile(surface, camera, shot)

        self.draw_effects(surface, camera, effects)

    def _draw_shadow(self, surface: pygame.Surface, camera: Camera, pos: Vec2) -> None:
        sprite = self.atlas["shadow"]
        x, y = camera.to_screen(pos)
        surface.blit(sprite, (x - sprite.get_width() // 2, y - sprite.get_height() // 2 + 2))

    def _draw_creep(self, surface: pygame.Surface, camera: Camera, creep) -> None:
        scale = creep.type.sprite_scale
        if creep.flash > 0:
            sprite = self.atlas.brightened(creep.type.sprite, config.FLASH)
            if scale > 1:
                sprite = pygame.transform.scale(
                    sprite, (sprite.get_width() * scale, sprite.get_height() * scale)
                )
        else:
            sprite = self.atlas.scaled(creep.type.sprite, scale)

        x, y = camera.to_screen(creep.world_pos)
        surface.blit(sprite, (x - sprite.get_width() // 2, y - sprite.get_height() // 2))

        if creep.is_slowed:
            # A ring rather than a tint: a tinted creep is hard to tell from a
            # flashing one, and the player needs to see at a glance which half
            # of a wave the ice tower actually caught.
            pygame.draw.circle(surface, config.FROST, (x, y), creep.radius + 2, width=1)
        if creep.is_poisoned:
            # Outside the slow ring, because a creep can carry both and the two
            # have to stay countable rather than blending into one halo.
            pygame.draw.circle(surface, config.VENOM, (x, y), creep.radius + 3, width=1)
        if creep.is_shielded:
            pygame.draw.circle(surface, config.SPARK, (x, y), creep.radius + 4, width=2)
        if creep.hp < creep.type.hp:
            self._draw_health_bar(surface, x, y - sprite.get_height() // 2 - 3, creep)

    def _draw_health_bar(self, surface: pygame.Surface, x: int, y: int, creep) -> None:
        width = HEALTH_BAR_WIDTH
        left = x - width // 2
        pygame.draw.rect(surface, config.DARK, (left - 1, y - 1, width + 2, 4))
        filled = max(1, int(width * creep.health_fraction))
        colour = config.GOOD if creep.health_fraction > 0.4 else config.BAD
        pygame.draw.rect(surface, colour, (left, y, filled, 2))

    def _draw_tower(self, surface: pygame.Surface, camera: Camera, tower) -> None:
        sprite = self.atlas[tower.type.sprite]
        x, y = camera.to_screen(tower.pos)
        surface.blit(sprite, (x - sprite.get_width() // 2, y - sprite.get_height() // 2))

        # Upgrade pips under the turret, one per level bought on any track.
        # Deliberately a *total* rather than three separate rows: from across
        # the board the question is "have I put anything into that one?", and
        # which track it went into is what the inspector is for.
        pips = min(tower.total_level, MAX_PIPS)
        if pips:
            left = x - (pips * 3 - 1) // 2
            for pip in range(pips):
                pygame.draw.rect(
                    surface, config.ACCENT, (left + pip * 3, y + 6, 2, 2)
                )

        if tower.muzzle_flash > 0:
            pygame.draw.circle(surface, config.WHITE, (x, y - 2), 2)

    def _draw_projectile(self, surface: pygame.Surface, camera: Camera, shot) -> None:
        sprite = self.atlas[shot.sprite]
        heading = shot.aim - shot.pos
        if not heading.is_zero():
            # Negated: pygame rotates counter-clockwise and screen y grows
            # downward, so an un-negated angle sends every sprite the wrong way.
            sprite = pygame.transform.rotate(sprite, -heading.angle() * 57.29577951308232)
        x, y = camera.to_screen(shot.pos)
        surface.blit(sprite, (x - sprite.get_width() // 2, y - sprite.get_height() // 2))

    # --- effects -------------------------------------------------------------
    def draw_effects(
        self, surface: pygame.Surface, camera: Camera, effects: Effects
    ) -> None:
        if not effects.enabled:
            return

        for spark in effects.sparks:
            x, y = camera.to_screen(spark.pos)
            surface.fill(spark.color, (x, y, 1, 1))

        font = _tiny_font()
        for number in effects.numbers:
            x, y = camera.to_screen(number.pos)
            label = font.render(number.text, False, number.color)
            surface.blit(label, (x - label.get_width() // 2, y - label.get_height()))


_FONT_CACHE: dict[int, pygame.font.Font] = {}


def _tiny_font(size: int = 9) -> pygame.font.Font:
    """The one font, cached.

    `pygame.font.Font(None, size)` is the built-in, which needs no asset and
    renders with anti-aliasing off (the `False` at every call site) so text
    survives the integer upscale as hard pixels like everything else.
    """
    if size not in _FONT_CACHE:
        if not pygame.font.get_init():
            pygame.font.init()
        _FONT_CACHE[size] = pygame.font.Font(None, size)
    return _FONT_CACHE[size]


def text(
    surface: pygame.Surface,
    message: str,
    x: int,
    y: int,
    color: tuple[int, int, int] = config.WHITE,
    size: int = 12,
    centred: bool = False,
) -> pygame.Rect:
    label = _tiny_font(size).render(message, False, color)
    if centred:
        x -= label.get_width() // 2
    surface.blit(label, (x, y))
    return pygame.Rect(x, y, label.get_width(), label.get_height())
