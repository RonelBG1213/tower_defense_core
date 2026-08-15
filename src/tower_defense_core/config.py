"""Constants shared across the game. Pure data -- imports nothing from pygame."""

from pathlib import Path

# --- paths -------------------------------------------------------------------
# config.py lives at src/tower_defense_core/config.py, so the project root is 3 up.
ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "data"
ASSETS_DIR = ROOT / "assets"
LEVELS_DIR = ROOT / "levels"

TOWERS_DATA = DATA_DIR / "towers.json"
CREEPS_DATA = DATA_DIR / "creeps.json"
DIFFICULTY_DATA = DATA_DIR / "difficulty.json"
SPRITE_ATLAS = ASSETS_DIR / "sprites.png"

# --- simulation --------------------------------------------------------------
# The sim advances in fixed ticks, never in real frame time. Everything that
# decides whether a wave leaks -- creep speeds, tower cooldowns, projectile
# flight -- is expressed in ticks or in pixels-per-tick, so a seeded map replays
# identically no matter what the frame rate did. Rendering is free to lag or
# race; the sim is not.
TICKS_PER_SEC = 60
DT = 1.0 / TICKS_PER_SEC

# Longest real interval a single frame may feed the accumulator. Without this a
# stall (dragging the window, a breakpoint) queues hundreds of ticks and the
# game fast-forwards through a wave the player never saw -- which in a tower
# defense means leaking a life to a window drag.
MAX_FRAME_TIME = 0.25

# --- rendering ---------------------------------------------------------------
TILE = 16

# The internal resolution everything is drawn at. The window scales this up by a
# whole number only -- fractional scaling is what makes pixel art look smeared.
INTERNAL_W = 480
INTERNAL_H = 270

DEFAULT_SCALE = 3
WINDOW_W = INTERNAL_W * DEFAULT_SCALE
WINDOW_H = INTERNAL_H * DEFAULT_SCALE

#: Top strip: lives, gold, wave counter.
HUD_H = 20
#: Bottom strip: the four tower cards you build from.
PALETTE_H = 32
#: What is left for the map itself. A map must fit inside this -- there is no
#: scrolling camera, because a tower defense you cannot see all of is a tower
#: defense you cannot plan.
VIEWPORT_H = INTERNAL_H - HUD_H - PALETTE_H

#: The largest map the viewport can show, in tiles. `make_level.py` and
#: `Level.problems()` both check against these, so an oversized map is caught
#: when it is written rather than when someone tries to play it.
MAX_MAP_COLS = INTERNAL_W // TILE
MAX_MAP_ROWS = VIEWPORT_H // TILE

FPS = 60
CAPTION = "Tower Defense Core"


def integer_scale(win_w: int, win_h: int) -> int:
    """Largest whole-number factor that fits the internal surface in the window.

    Never returns 0 -- on a window smaller than the internal resolution we scale
    by 1 and let the edges crop rather than collapsing the surface to nothing.
    """
    return max(1, min(win_w // INTERNAL_W, win_h // INTERNAL_H))


def letterbox_offset(win_w: int, win_h: int) -> tuple[int, int]:
    """Top-left corner of the scaled surface inside the window."""
    scale = integer_scale(win_w, win_h)
    return (
        (win_w - INTERNAL_W * scale) // 2,
        (win_h - INTERNAL_H * scale) // 2,
    )


def window_to_internal(px: int, py: int, win_w: int, win_h: int) -> tuple[int, int]:
    """Window pixel -> internal-surface pixel.

    Every frame needs this: the mouse arrives in window coordinates but the plot
    under the cursor is decided in the 480x270 space. Getting it wrong builds a
    tower somewhere other than where you clicked, so it is kept pure and tested
    rather than inlined into the input code.
    """
    scale = integer_scale(win_w, win_h)
    off_x, off_y = letterbox_offset(win_w, win_h)
    return ((px - off_x) // scale, (py - off_y) // scale)


# --- sprite atlas ------------------------------------------------------------
# The order cells appear in assets/sprites.png. Declared here, in the one module
# that imports nothing, so the art generator and the atlas loader cannot drift
# apart -- and so a test can check that every sprite named in data/*.json
# actually exists without pulling pygame into the logic suite.
#
# Adding a sprite means appending here and painting it in tools/gen_art.py.
SPRITE_ORDER = (
    # terrain
    "grass",
    "path",
    "plot",
    "rock",
    "spawn",
    "goal",
    # towers
    "arrow",
    "cannon",
    "ice",
    "poison",
    "laser",
    "chaos",
    # creeps
    "runner",
    "grunt",
    "brute",
    "swarm",
    "warded",
    "warlord",
    # projectiles
    "bolt",
    "shell",
    "shard",
    "venom",
    "spark",
    "rift",
    # misc
    "shadow",
)
ATLAS_COLUMNS = 8


def sprite_index(name: str) -> int:
    return SPRITE_ORDER.index(name)


# --- palette -----------------------------------------------------------------
# Kept small and named so the whole game reads as one coherent set of colors.
BLACK = (0, 0, 0)
LETTERBOX = (12, 12, 16)
WHITE = (236, 239, 244)
GREY = (120, 128, 140)
DARK = (28, 30, 38)
PANEL = (20, 22, 28)
ACCENT = (216, 168, 74)
GOOD = (126, 186, 116)
BAD = (198, 84, 78)
GOLD = (222, 184, 88)
FROST = (128, 190, 214)
SPARK = (196, 150, 226)
#: The poison ring. Deliberately nothing like FROST: a creep can carry both at
#: once, and two rings that read as the same colour say nothing.
VENOM = (146, 200, 104)
#: The buildable tint and the "you cannot build there" tint. One pair, used by
#: the overlay and nothing else, so a refusal always looks the same.
BUILD_OK = (110, 190, 130)
BUILD_NO = (198, 84, 78)

#: Added to every channel of a creep sprite on the tick it is hit. Added rather
#: than flooded -- see `render.atlas.Atlas.brightened`. Enough to read as a
#: flash, not so much that the sprite clips to a white block.
FLASH = (104, 104, 104)
