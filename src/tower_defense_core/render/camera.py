"""Where the map sits inside the viewport.

There is no scrolling camera and there is not going to be one: a tower defense
you cannot see all of is a tower defense you cannot plan. This module does one
thing -- centre the map in the strip between the HUD and the build palette, and
convert between map pixels and screen pixels in both directions.

Both directions matter. Drawing goes map -> screen; deciding which plot the
mouse is over goes screen -> map, and a mismatch between the two builds a tower
somewhere other than where the player clicked.
"""

from __future__ import annotations

from dataclasses import dataclass

from .. import config
from ..core.vec2 import Vec2


@dataclass(frozen=True)
class Camera:
    """A fixed offset, and the shake applied on top of it.

    Shake is a *presentation* offset only. It moves what is drawn, never what
    anything is asked about -- `screen_to_tile` deliberately ignores it, so a
    leak shaking the board cannot make the player misclick a plot.
    """

    offset_x: int
    offset_y: int
    shake_x: int = 0
    shake_y: int = 0

    @classmethod
    def centred(cls, map_w: int, map_h: int) -> "Camera":
        return cls(
            offset_x=(config.INTERNAL_W - map_w) // 2,
            offset_y=config.HUD_H + (config.VIEWPORT_H - map_h) // 2,
        )

    def shaken(self, dx: int, dy: int) -> "Camera":
        return Camera(self.offset_x, self.offset_y, dx, dy)

    # --- map -> screen -------------------------------------------------------
    def to_screen(self, pos: Vec2) -> tuple[int, int]:
        return (
            int(pos.x) + self.offset_x + self.shake_x,
            int(pos.y) + self.offset_y + self.shake_y,
        )

    def tile_to_screen(self, tx: int, ty: int, tile: int = config.TILE) -> tuple[int, int]:
        """Top-left corner of a tile, for blitting a terrain cell."""
        return (
            tx * tile + self.offset_x + self.shake_x,
            ty * tile + self.offset_y + self.shake_y,
        )

    # --- screen -> map -------------------------------------------------------
    def screen_to_tile(self, sx: int, sy: int, tile: int = config.TILE) -> tuple[int, int]:
        """Which tile a point on the internal surface is over.

        Floor division on the *unshaken* offset, and floored rather than
        truncated so a click one pixel left of the map gives -1 rather than 0 --
        which would otherwise make the leftmost column swallow clicks that
        missed the map entirely.
        """
        return (
            (sx - self.offset_x) // tile,
            (sy - self.offset_y) // tile,
        )

    def is_over_map(self, sx: int, sy: int, map_w: int, map_h: int) -> bool:
        return (
            self.offset_x <= sx < self.offset_x + map_w
            and self.offset_y <= sy < self.offset_y + map_h
        )
