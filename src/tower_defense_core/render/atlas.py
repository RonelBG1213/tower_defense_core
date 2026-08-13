"""Loads `assets/sprites.png` and hands out cells by name.

Names, not indices, everywhere outside this module. `data/creeps.json` says
`"sprite": "brute"`, and the cell that ends up on screen is decided here -- so
reordering the atlas is a change to one tuple in config.py rather than a hunt
through the renderer for magic numbers.
"""

from __future__ import annotations

import pygame

from .. import config


class MissingAtlasError(RuntimeError):
    """The atlas has not been generated yet.

    Its own error type because the fix is a specific command, and a bare
    `FileNotFoundError` on a PNG says nothing about which one to run.
    """


class Atlas:
    def __init__(self, surface: pygame.Surface, cell: int = config.TILE) -> None:
        self.cell = cell
        self.surface = surface
        self._cells: dict[str, pygame.Surface] = {}

        columns = config.ATLAS_COLUMNS
        needed_rows = (len(config.SPRITE_ORDER) + columns - 1) // columns
        needed_columns = min(columns, len(config.SPRITE_ORDER))
        # Both dimensions: a stale atlas built before a sprite was added is
        # usually too narrow rather than too short, and slicing past the edge
        # raises a ValueError that says nothing about which command fixes it.
        if (
            surface.get_height() < needed_rows * cell
            or surface.get_width() < needed_columns * cell
        ):
            raise MissingAtlasError(
                f"{config.SPRITE_ATLAS.name} is too small for "
                f"{len(config.SPRITE_ORDER)} sprites -- it needs "
                f"{needed_columns}x{needed_rows} cells of {cell}px. "
                "Rerun `python tools/gen_art.py`"
            )

        for index, name in enumerate(config.SPRITE_ORDER):
            rect = pygame.Rect(
                (index % columns) * cell, (index // columns) * cell, cell, cell
            )
            self._cells[name] = surface.subsurface(rect).copy()

    def __getitem__(self, name: str) -> pygame.Surface:
        try:
            return self._cells[name]
        except KeyError:
            known = ", ".join(config.SPRITE_ORDER)
            raise KeyError(f"no sprite '{name}' in the atlas; it holds: {known}") from None

    def __contains__(self, name: str) -> bool:
        return name in self._cells

    def brightened(self, name: str, amount: tuple[int, int, int]) -> pygame.Surface:
        """A copy with `amount` *added* to every channel. The hit flash.

        Additive, not a flood. Flooding with white -- `BLEND_RGB_MAX` against
        (255, 255, 255) -- clamps every pixel to white and throws the sprite's
        internal detail away. That is survivable for a small creep with
        transparent margins, because the silhouette still reads. The warlord
        fills its whole cell and is drawn at 2x, so flooding turned the boss of
        the game into a plain white rectangle the size of four tiles.

        Adding keeps the relative structure: a dark visor stays darker than the
        face around it, and the sprite still reads as itself while it is lit up.

        Built on demand and not cached: it happens for a handful of creeps for
        six ticks, and a cache keyed by colour is more bookkeeping than the
        blits cost.
        """
        flashed = self[name].copy()
        flashed.fill((*amount, 0), special_flags=pygame.BLEND_RGB_ADD)
        return flashed

    def scaled(self, name: str, factor: int) -> pygame.Surface:
        """A whole-number upscale, for creeps with `sprite_scale` above 1.

        `pygame.transform.scale` with integer factors is nearest-neighbour, so
        the pixels stay hard -- which is what `--smoke` checks and what a
        fractional factor would quietly ruin.
        """
        if factor <= 1:
            return self[name]
        cell = self[name]
        return pygame.transform.scale(
            cell, (cell.get_width() * factor, cell.get_height() * factor)
        )


def load(path=None) -> Atlas:
    path = path or config.SPRITE_ATLAS
    if not path.exists():
        raise MissingAtlasError(
            f"{path} does not exist -- run `python tools/gen_art.py` to build it"
        )
    # convert_alpha needs a display; the caller sets one up first when there is
    # a window. Headless tools get the unconverted surface, which draws fine.
    surface = pygame.image.load(str(path))
    if pygame.display.get_surface() is not None:
        surface = surface.convert_alpha()
    return Atlas(surface)
