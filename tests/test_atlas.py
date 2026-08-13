"""Keeps the content files, `config.SPRITE_ORDER` and the painted PNG in step.

Three things can disagree about which sprites exist, and every disagreement is
silent at runtime: a creep draws as a blank cell, or as whatever sprite happens
to sit at the index it asked for. That is a bug you find by squinting, so it is
checked here instead.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

from tower_defense_core import config
from tower_defense_core.game.creeps import load_creeps
from tower_defense_core.game.towers import load_towers

ROOT = Path(__file__).resolve().parents[1]


def load_gen_art():
    """Import tools/gen_art.py without it being an installed package."""
    spec = importlib.util.spec_from_file_location("gen_art", ROOT / "tools" / "gen_art.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules["gen_art"] = module
    spec.loader.exec_module(module)
    return module


def test_sprite_order_has_no_duplicates() -> None:
    # A duplicate silently shifts every index after it.
    assert len(set(config.SPRITE_ORDER)) == len(config.SPRITE_ORDER)


def test_every_creep_sprite_exists_in_the_order() -> None:
    for creep in load_creeps(config.CREEPS_DATA).values():
        assert creep.sprite in config.SPRITE_ORDER, f"{creep.id} draws as '{creep.sprite}'"


def test_every_tower_and_projectile_sprite_exists_in_the_order() -> None:
    for tower in load_towers(config.TOWERS_DATA).values():
        assert tower.sprite in config.SPRITE_ORDER, tower.id
        for index, tier in enumerate(tower.tiers):
            assert tier.projectile_sprite in config.SPRITE_ORDER, f"{tower.id} tier {index}"


def test_the_terrain_sprites_the_renderer_needs_all_exist() -> None:
    for name in ("grass", "path", "plot", "rock", "spawn", "goal", "shadow"):
        assert name in config.SPRITE_ORDER


def test_the_generator_paints_exactly_the_declared_sprites() -> None:
    # Both directions. A missing painter leaves a blank cell; a painter with no
    # slot is a sprite someone forgot to register, which never appears at all.
    painters = set(load_gen_art().PAINTERS)
    assert painters == set(config.SPRITE_ORDER)


def test_the_atlas_on_disk_matches_the_declared_layout() -> None:
    if not config.SPRITE_ATLAS.exists():
        pytest.skip("no atlas built yet -- run `python tools/gen_art.py`")

    import pygame

    pygame.init()
    surface = pygame.image.load(str(config.SPRITE_ATLAS))
    columns = config.ATLAS_COLUMNS
    rows = (len(config.SPRITE_ORDER) + columns - 1) // columns

    assert surface.get_width() == columns * config.TILE
    assert surface.get_height() == rows * config.TILE
    pygame.quit()


def test_no_declared_sprite_cell_is_entirely_empty() -> None:
    """Every registered sprite actually got painted.

    A painter that draws nothing -- or draws outside its cell -- produces a
    fully transparent tile, and the thing using it becomes invisible in game
    without anything failing.
    """
    if not config.SPRITE_ATLAS.exists():
        pytest.skip("no atlas built yet -- run `python tools/gen_art.py`")

    import pygame

    pygame.init()
    # No convert_alpha(): converting needs a display, and the PNG already
    # carries per-pixel alpha, which is all this test reads.
    atlas = pygame.image.load(str(config.SPRITE_ATLAS))
    cell = config.TILE

    for index, name in enumerate(config.SPRITE_ORDER):
        x = (index % config.ATLAS_COLUMNS) * cell
        y = (index // config.ATLAS_COLUMNS) * cell
        opaque = sum(
            1
            for py in range(y, y + cell)
            for px in range(x, x + cell)
            if atlas.get_at((px, py)).a > 0
        )
        assert opaque > 0, f"'{name}' painted nothing into its cell"
    pygame.quit()
