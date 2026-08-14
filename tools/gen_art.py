"""Paints `assets/sprites.png`.

The art is generated, never committed. Two reasons: nothing binary goes in the
repo, and no amount of not-being-an-artist blocks the code. Replacing this with
real art means dropping in a PNG with the same cell layout -- the game reads
cells by index and does not care what is in them.

Everything here is drawn with hard edges and no anti-aliasing. A pixel-art game
scaled up by whole numbers turns any soft edge into a smear, and `main.py
--smoke` fails the build if one appears.

    python tools/gen_art.py
"""

from __future__ import annotations

import os
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

# No window is needed to paint into a surface, and asking for one on a headless
# machine fails outright.
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame  # noqa: E402

from tower_defense_core import config  # noqa: E402

CELL = config.TILE

# Fixed seed: the speckles on the grass are decoration, but a build that
# produces a different PNG every time makes "did the art change?" unanswerable.
RNG = random.Random(20260812)

TRANSPARENT = (0, 0, 0, 0)


# --- terrain ------------------------------------------------------------------
def paint_grass(surface: pygame.Surface) -> None:
    surface.fill((44, 66, 48))
    for _ in range(9):
        x, y = RNG.randrange(CELL), RNG.randrange(CELL)
        surface.set_at((x, y), (38, 58, 42))
    for _ in range(4):
        x, y = RNG.randrange(CELL), RNG.randrange(CELL)
        surface.set_at((x, y), (54, 80, 56))


def paint_path(surface: pygame.Surface) -> None:
    # Markedly lighter and warmer than the grass. The route is the single most
    # important thing to read at a glance -- a player who cannot instantly see
    # where creeps will walk cannot place a tower on purpose.
    surface.fill((116, 100, 76))
    for _ in range(8):
        x, y = RNG.randrange(CELL), RNG.randrange(CELL)
        surface.set_at((x, y), (104, 89, 68))
    for _ in range(4):
        x, y = RNG.randrange(CELL), RNG.randrange(CELL)
        surface.set_at((x, y), (132, 116, 90))


def paint_plot(surface: pygame.Surface) -> None:
    # A pale sandy pad with a dark empty socket in the middle. Warm and light,
    # deliberately the opposite of the rock's cold dark grey: an empty plot has
    # to advertise itself as somewhere you may build from across the board,
    # without an overlay having to say so.
    surface.fill((44, 66, 48))
    pygame.draw.rect(surface, (150, 140, 112), (1, 1, CELL - 2, CELL - 2))
    pygame.draw.rect(surface, (188, 178, 146), (1, 1, CELL - 2, 2))
    pygame.draw.rect(surface, (108, 100, 78), (1, CELL - 3, CELL - 2, 2))
    # The socket. Reads as a mounting point rather than as a flat tile.
    pygame.draw.rect(surface, (86, 80, 62), (4, 5, CELL - 8, CELL - 9))
    pygame.draw.rect(surface, (64, 60, 46), (5, 6, CELL - 10, CELL - 11))


def paint_rock(surface: pygame.Surface) -> None:
    # Dark, cold and mossy. Scenery you cannot use, and it should read that way
    # at a glance -- the border of every map is made of this.
    surface.fill((44, 66, 48))
    body = pygame.Rect(0, 1, CELL, CELL - 2)
    pygame.draw.rect(surface, (48, 54, 58), body)
    pygame.draw.rect(surface, (68, 78, 78), (body.x, body.y, body.width, 2))
    pygame.draw.rect(surface, (30, 35, 38), (body.x, body.bottom - 2, body.width, 2))
    pygame.draw.rect(surface, (58, 76, 60), (body.x + 2, body.y + 4, 3, 2))
    pygame.draw.rect(surface, (58, 76, 60), (body.x + 9, body.y + 8, 4, 2))


def paint_spawn(surface: pygame.Surface) -> None:
    # A dark arch on path-coloured ground -- creeps come *out* of it, so it
    # reads as an opening rather than as an objective.
    paint_path(surface)
    pygame.draw.rect(surface, (52, 34, 44), (2, 1, CELL - 4, CELL - 2))
    pygame.draw.rect(surface, (24, 16, 22), (4, 3, CELL - 8, CELL - 4))
    pygame.draw.rect(surface, (176, 84, 96), (4, 3, CELL - 8, 1))


def paint_goal(surface: pygame.Surface) -> None:
    # The thing you are defending. Bright, warm, and the only gold on the map
    # apart from the HUD, so a leak reads instantly as "it got to *that*".
    paint_path(surface)
    pygame.draw.rect(surface, (58, 50, 34), (2, 2, CELL - 4, CELL - 4))
    pygame.draw.rect(surface, (214, 172, 78), (3, 3, CELL - 6, CELL - 6))
    pygame.draw.rect(surface, (250, 226, 150), (4, 4, CELL - 8, 2))
    pygame.draw.rect(surface, (140, 104, 40), (4, CELL - 6, CELL - 8, 2))


# --- towers -------------------------------------------------------------------
def _turret(
    surface: pygame.Surface,
    base: tuple[int, int, int],
    main: tuple[int, int, int],
    light: tuple[int, int, int],
    width: int,
    height: int,
) -> pygame.Rect:
    """A stone footing with a coloured head on it.

    Every tower shares the footing so the six read as one family, and differs
    in the head so they are told apart by colour and silhouette at 1x.
    """
    pygame.draw.rect(surface, (58, 58, 66), (2, CELL - 6, CELL - 4, 5))
    pygame.draw.rect(surface, (86, 88, 96), (2, CELL - 6, CELL - 4, 2))

    rect = pygame.Rect(0, 0, width, height)
    rect.center = (CELL // 2, CELL // 2 - 1)
    pygame.draw.rect(surface, base, rect)
    pygame.draw.rect(surface, main, rect.inflate(-2, -2))
    pygame.draw.rect(surface, light, (rect.x + 1, rect.y + 1, rect.width - 2, 2))
    return rect


def paint_arrow(surface: pygame.Surface) -> None:
    # Slim and green. The cheap one, and the silhouette says "small".
    rect = _turret(surface, (46, 78, 54), (104, 156, 96), (156, 202, 140), 8, 9)
    pygame.draw.rect(surface, (216, 226, 200), (rect.centerx - 1, rect.y - 3, 2, 4))


def paint_cannon(surface: pygame.Surface) -> None:
    # Squat, wide and rust-red -- heavy, slow, hits hard.
    rect = _turret(surface, (86, 40, 34), (176, 88, 68), (216, 136, 108), 12, 8)
    pygame.draw.rect(surface, (52, 52, 58), (rect.centerx - 2, rect.y - 4, 5, 5))
    pygame.draw.rect(surface, (96, 98, 106), (rect.centerx - 2, rect.y - 4, 5, 1))


def paint_ice(surface: pygame.Surface) -> None:
    # Pale blue, tall, crystalline. Cold on sight, which is the whole cue.
    rect = _turret(surface, (46, 78, 96), (110, 170, 200), (176, 224, 240), 8, 11)
    pygame.draw.rect(surface, (222, 244, 252), (rect.centerx - 1, rect.y - 4, 2, 5))
    surface.set_at((rect.centerx - 3, rect.y - 1), (200, 234, 248))
    surface.set_at((rect.centerx + 3, rect.y - 1), (200, 234, 248))


def paint_poison(surface: pygame.Surface) -> None:
    # A squat vat with a bubbling green throat. Organic where the others are
    # mechanical, because what it does is not an impact.
    rect = _turret(surface, (36, 66, 40), (96, 156, 84), (150, 208, 128), 10, 9)
    pygame.draw.rect(surface, (46, 74, 44), (rect.centerx - 2, rect.y - 4, 5, 5))
    pygame.draw.rect(surface, (168, 226, 118), (rect.centerx - 1, rect.y - 3, 3, 3))
    surface.set_at((rect.centerx, rect.y - 5), (206, 246, 160))
    surface.set_at((rect.centerx + 2, rect.y - 6), (206, 246, 160))


def paint_laser(surface: pygame.Surface) -> None:
    # Violet with a bright emitter. The expensive one; it should look it.
    rect = _turret(surface, (66, 44, 96), (146, 108, 200), (196, 168, 234), 9, 10)
    pygame.draw.rect(surface, (238, 226, 250), (rect.centerx - 2, rect.y - 5, 5, 2))
    pygame.draw.rect(surface, (238, 226, 250), (rect.centerx - 1, rect.y - 3, 2, 3))
    surface.set_at((rect.centerx, rect.y - 6), (255, 255, 255))


def paint_chaos(surface: pygame.Surface) -> None:
    # No two edges alike, and one pixel of four of the other towers' colours
    # ringing the head -- the sprite says "it is all of them and none of them"
    # before the player has watched a single shot rotate.
    rect = _turret(surface, (74, 40, 78), (172, 92, 176), (226, 158, 226), 10, 11)
    pygame.draw.rect(surface, (250, 230, 250), (rect.centerx - 1, rect.y - 5, 3, 6))
    surface.set_at((rect.x, rect.y - 1), (176, 88, 68))       # cannon
    surface.set_at((rect.right - 1, rect.y - 1), (110, 170, 200))  # ice
    surface.set_at((rect.x + 1, rect.bottom - 2), (96, 156, 84))   # poison
    surface.set_at((rect.right - 2, rect.bottom - 2), (146, 108, 200))  # laser


# --- creeps -------------------------------------------------------------------
def _body(
    surface: pygame.Surface,
    main: tuple[int, int, int],
    dark: tuple[int, int, int],
    light: tuple[int, int, int],
    width: int,
    height: int,
) -> pygame.Rect:
    """A blocky body centred in the cell, lit from above."""
    rect = pygame.Rect(0, 0, width, height)
    rect.center = (CELL // 2, CELL // 2 + 1)
    pygame.draw.rect(surface, dark, rect)
    pygame.draw.rect(surface, main, rect.inflate(-2, -2))
    pygame.draw.rect(surface, light, (rect.x + 1, rect.y + 1, rect.width - 2, 2))
    return rect


def paint_runner(surface: pygame.Surface) -> None:
    # Small, narrow, bright yellow. Reads as "quick" before it has moved.
    rect = _body(surface, (226, 202, 92), (128, 108, 40), (250, 238, 168), 6, 8)
    surface.set_at((rect.centerx - 1, rect.centery), (40, 34, 20))
    surface.set_at((rect.centerx + 1, rect.centery), (40, 34, 20))


def paint_grunt(surface: pygame.Surface) -> None:
    rect = _body(surface, (176, 88, 96), (94, 40, 46), (216, 140, 146), 9, 11)
    surface.set_at((rect.centerx - 2, rect.centery), (28, 20, 22))
    surface.set_at((rect.centerx + 2, rect.centery), (28, 20, 22))


def paint_swarm(surface: pygame.Surface) -> None:
    # Three tiny bodies in one cell -- the sprite itself says "there will be a
    # lot of these", which is the only warning the player gets before a wave.
    for offset_x, offset_y in ((-3, -2), (2, 0), (-1, 3)):
        rect = pygame.Rect(0, 0, 4, 4)
        rect.center = (CELL // 2 + offset_x, CELL // 2 + offset_y)
        pygame.draw.rect(surface, (92, 58, 96), rect)
        pygame.draw.rect(surface, (152, 106, 168), rect.inflate(-2, -2))


def paint_brute(surface: pygame.Surface) -> None:
    # Wide, grey, plated. The armour is the point, so it is drawn on.
    rect = _body(surface, (118, 124, 132), (54, 58, 66), (166, 172, 182), 13, 12)
    pygame.draw.rect(surface, (78, 84, 94), (rect.x + 2, rect.centery - 1, rect.width - 4, 2))
    pygame.draw.rect(surface, (180, 188, 198), (rect.x + 1, rect.y + 3, rect.width - 2, 1))
    surface.set_at((rect.centerx - 3, rect.centery + 2), (232, 96, 72))
    surface.set_at((rect.centerx + 3, rect.centery + 2), (232, 96, 72))


def paint_warded(surface: pygame.Surface) -> None:
    # Ringed in warm orange -- deliberately the *opposite* end of the spectrum
    # from the ice tower's blue, because what it does is ignore the ice.
    rect = _body(surface, (204, 130, 62), (108, 64, 28), (238, 182, 118), 9, 10)
    pygame.draw.rect(surface, (250, 214, 150), rect.inflate(4, 4), width=1)
    surface.set_at((rect.centerx - 2, rect.centery), (36, 24, 14))
    surface.set_at((rect.centerx + 2, rect.centery), (36, 24, 14))


def paint_warlord(surface: pygame.Surface) -> None:
    # Fills its cell: the renderer draws it at 2x and anything with a margin
    # would float inside a 32px footprint.
    #
    # Dark rather than pale, and heavily detailed. An earlier version was a
    # light lavender block, and filling a whole cell with one pale colour and
    # then doubling it produced a featureless white square -- the boss of the
    # game read as a missing texture. At 2x a sprite needs internal structure,
    # not just a silhouette.
    rect = _body(surface, (86, 68, 118), (34, 26, 52), (140, 118, 176), 14, 14)

    # A bone crown along the top, and pauldrons at the shoulders. Both break the
    # outline so the shape is not a rectangle at any zoom.
    for x in range(rect.x + 1, rect.right - 1, 3):
        pygame.draw.rect(surface, (236, 228, 210), (x, rect.y - 2, 2, 3))
    pygame.draw.rect(surface, (176, 150, 208), (rect.x, rect.y + 3, 3, 4))
    pygame.draw.rect(surface, (176, 150, 208), (rect.right - 3, rect.y + 3, 3, 4))

    # A dark visor band with two burning eyes in it -- the one warm colour on an
    # otherwise cold sprite, so the face is what the eye lands on.
    pygame.draw.rect(surface, (28, 22, 40), (rect.x + 3, rect.centery, rect.width - 6, 4))
    pygame.draw.rect(surface, (252, 108, 84), (rect.centerx - 3, rect.centery + 1, 2, 2))
    pygame.draw.rect(surface, (252, 108, 84), (rect.centerx + 2, rect.centery + 1, 2, 2))


# --- projectiles and effects ---------------------------------------------------
def paint_bolt(surface: pygame.Surface) -> None:
    # Drawn pointing right; the renderer rotates it to match its heading.
    mid = CELL // 2
    pygame.draw.rect(surface, (228, 232, 200), (mid - 3, mid - 1, 6, 2))
    pygame.draw.rect(surface, (250, 250, 230), (mid + 2, mid - 1, 2, 2))


def paint_shell(surface: pygame.Surface) -> None:
    mid = CELL // 2
    pygame.draw.rect(surface, (60, 58, 60), (mid - 2, mid - 2, 5, 5))
    pygame.draw.rect(surface, (128, 124, 126), (mid - 1, mid - 2, 3, 2))


def paint_shard(surface: pygame.Surface) -> None:
    mid = CELL // 2
    pygame.draw.rect(surface, (168, 220, 240), (mid - 1, mid - 3, 2, 6))
    pygame.draw.rect(surface, (232, 250, 255), (mid - 2, mid - 1, 4, 2))


def paint_venom(surface: pygame.Surface) -> None:
    # A blob, not a dart. It should look like something thrown rather than fired.
    mid = CELL // 2
    pygame.draw.rect(surface, (86, 140, 70), (mid - 2, mid - 2, 5, 5))
    pygame.draw.rect(surface, (168, 226, 118), (mid - 1, mid - 2, 3, 3))
    surface.set_at((mid + 2, mid + 2), (206, 246, 160))


def paint_rift(surface: pygame.Surface) -> None:
    # A ragged cross with a white core -- deliberately unlike the other four, so
    # a chaos shot is identifiable in flight even when its mode is not.
    mid = CELL // 2
    pygame.draw.rect(surface, (172, 92, 176), (mid - 3, mid - 1, 7, 2))
    pygame.draw.rect(surface, (172, 92, 176), (mid - 1, mid - 3, 2, 7))
    pygame.draw.rect(surface, (250, 230, 250), (mid - 1, mid - 1, 2, 2))
    surface.set_at((mid - 3, mid - 2), (226, 158, 226))
    surface.set_at((mid + 2, mid + 1), (226, 158, 226))


def paint_spark(surface: pygame.Surface) -> None:
    mid = CELL // 2
    pygame.draw.rect(surface, (222, 196, 250), (mid - 3, mid - 1, 7, 2))
    pygame.draw.rect(surface, (255, 255, 255), (mid - 1, mid - 3, 2, 6))


def paint_shadow(surface: pygame.Surface) -> None:
    # Sits under every creep. Without it, things look like they are floating
    # over the path rather than walking on it -- the cheapest depth cue there is.
    pygame.draw.ellipse(surface, (0, 0, 0, 90), (3, CELL - 6, CELL - 6, 5))


PAINTERS = {
    "grass": paint_grass,
    "path": paint_path,
    "plot": paint_plot,
    "rock": paint_rock,
    "spawn": paint_spawn,
    "goal": paint_goal,
    "arrow": paint_arrow,
    "cannon": paint_cannon,
    "ice": paint_ice,
    "poison": paint_poison,
    "laser": paint_laser,
    "chaos": paint_chaos,
    "runner": paint_runner,
    "grunt": paint_grunt,
    "swarm": paint_swarm,
    "brute": paint_brute,
    "warded": paint_warded,
    "warlord": paint_warlord,
    "bolt": paint_bolt,
    "shell": paint_shell,
    "shard": paint_shard,
    "venom": paint_venom,
    "spark": paint_spark,
    "rift": paint_rift,
    "shadow": paint_shadow,
}


def main() -> int:
    pygame.init()

    missing = [name for name in config.SPRITE_ORDER if name not in PAINTERS]
    if missing:
        print(f"no painter for: {', '.join(missing)}", file=sys.stderr)
        return 1

    extra = [name for name in PAINTERS if name not in config.SPRITE_ORDER]
    if extra:
        # A painter nobody asks for is a sprite someone forgot to register, and
        # it would silently never appear in the game.
        print(
            f"painter with no slot in config.SPRITE_ORDER: {', '.join(sorted(extra))}",
            file=sys.stderr,
        )
        return 1

    columns = config.ATLAS_COLUMNS
    rows = (len(config.SPRITE_ORDER) + columns - 1) // columns
    atlas = pygame.Surface((columns * CELL, rows * CELL), pygame.SRCALPHA)
    atlas.fill(TRANSPARENT)

    for index, name in enumerate(config.SPRITE_ORDER):
        cell = pygame.Surface((CELL, CELL), pygame.SRCALPHA)
        cell.fill(TRANSPARENT)
        PAINTERS[name](cell)
        atlas.blit(cell, ((index % columns) * CELL, (index // columns) * CELL))

    config.ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    pygame.image.save(atlas, str(config.SPRITE_ATLAS))
    pygame.quit()

    print(
        f"wrote {config.SPRITE_ATLAS.relative_to(ROOT)}  "
        f"({len(config.SPRITE_ORDER)} sprites, {columns}x{rows} cells of {CELL}px)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
