"""Where the map sits, and the round trip between screen and tile.

A mismatch between the two directions builds a tower somewhere other than where
the player clicked, which is the single most annoying bug this game could have.
"""

from __future__ import annotations

from tower_defense_core import config
from tower_defense_core.core.vec2 import Vec2
from tower_defense_core.render.camera import Camera


def test_a_map_is_centred_in_the_viewport() -> None:
    camera = Camera.centred(480, 208)
    assert camera.offset_x == 0
    assert camera.offset_y == config.HUD_H + (config.VIEWPORT_H - 208) // 2


def test_a_narrow_map_is_centred_horizontally() -> None:
    camera = Camera.centred(320, 160)
    assert camera.offset_x == (config.INTERNAL_W - 320) // 2


def test_the_map_never_overlaps_the_hud_or_the_palette() -> None:
    camera = Camera.centred(480, config.VIEWPORT_H)
    assert camera.offset_y >= config.HUD_H
    assert camera.offset_y + config.VIEWPORT_H <= config.INTERNAL_H - config.PALETTE_H


def test_tile_and_screen_round_trip() -> None:
    camera = Camera.centred(480, 208)
    for tile in [(0, 0), (5, 3), (29, 12)]:
        sx, sy = camera.tile_to_screen(*tile)
        # Aim at the middle of the tile, the way a click lands.
        assert camera.screen_to_tile(sx + 8, sy + 8) == tile


def test_a_click_just_left_of_the_map_reads_as_off_the_map() -> None:
    """Floored, not truncated.

    Truncating division would make -1 pixels read as tile 0, so the leftmost
    column would swallow clicks that missed the map entirely.
    """
    camera = Camera(offset_x=40, offset_y=25)
    assert camera.screen_to_tile(39, 33)[0] == -1
    assert camera.screen_to_tile(40, 33)[0] == 0


def test_is_over_map_bounds_both_ends() -> None:
    camera = Camera(offset_x=10, offset_y=25)
    assert camera.is_over_map(10, 25, 100, 80)
    assert camera.is_over_map(109, 104, 100, 80)
    assert not camera.is_over_map(9, 25, 100, 80)
    assert not camera.is_over_map(110, 25, 100, 80)


def test_shake_moves_what_is_drawn() -> None:
    camera = Camera(offset_x=10, offset_y=20).shaken(3, -2)
    assert camera.to_screen(Vec2(0, 0)) == (13, 18)


def test_shake_does_not_move_where_a_click_lands() -> None:
    """A leak shaking the board must not make the player misclick a plot.

    Shake is a presentation offset only -- `screen_to_tile` ignores it, which is
    the whole reason it is a separate pair of fields rather than folded into the
    offset.
    """
    still = Camera(offset_x=10, offset_y=20)
    shaking = still.shaken(4, -3)
    assert shaking.screen_to_tile(90, 100) == still.screen_to_tile(90, 100)
