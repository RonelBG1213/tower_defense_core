"""The two strips the board sits between: status on top, build palette below.

The palette is the game's whole input vocabulary made visible. A player who can
see six cards with prices on them does not need to be told the keys, and a card
greyed out because it costs more than they have answers "why did nothing
happen?" before it is asked.

Layout constants live here rather than in config.py because they are facts about
this particular HUD, and the hit-testing (`card_at`) has to agree with the
drawing exactly -- keeping both in one file is what makes that checkable.
"""

from __future__ import annotations

import pygame

from .. import config
from ..game.run import Run
from ..game.towers import TowerType
from ..game.world import INTERWAVE_TICKS, World
from .renderer import text

#: Build cards, left to right. The order the number keys 1-6 map to, and
#: roughly the order the campaign expects you to be able to afford them in.
CARD_ORDER = ("arrow", "cannon", "ice", "poison", "laser", "chaos")

#: Sized so six cards and their gaps fill the internal width with a small
#: margin. Wide enough for the longest blurb in data/towers.json -- if a blurb
#: starts running off the end, shorten the blurb rather than the card, because
#: six cards is the whole vocabulary and they have to stay side by side. A
#: second row would cost a row of map, and a tower defense you cannot see all of
#: is a tower defense you cannot plan.
CARD_W = 74
CARD_H = 26
CARD_GAP = 4
CARD_Y = config.INTERNAL_H - config.PALETTE_H + 3


def card_rects() -> list[pygame.Rect]:
    """Where the six cards are. The single source both drawing and clicking use."""
    total = len(CARD_ORDER) * CARD_W + (len(CARD_ORDER) - 1) * CARD_GAP
    left = (config.INTERNAL_W - total) // 2
    return [
        pygame.Rect(left + index * (CARD_W + CARD_GAP), CARD_Y, CARD_W, CARD_H)
        for index in range(len(CARD_ORDER))
    ]


def card_at(sx: int, sy: int) -> str | None:
    """Which tower the palette point (sx, sy) selects, if any."""
    for rect, tower_id in zip(card_rects(), CARD_ORDER):
        if rect.collidepoint(sx, sy):
            return tower_id
    return None


#: Left edge of the wave counter. The difficulty tag has to stay clear of it.
WAVE_X = config.INTERNAL_W - 132


def draw_status(
    surface: pygame.Surface, run: Run, world: World, difficulty=None
) -> None:
    """The top strip: lives, gold, map, wave, and what happens next."""
    pygame.draw.rect(surface, config.PANEL, (0, 0, config.INTERNAL_W, config.HUD_H))
    pygame.draw.rect(surface, config.DARK, (0, config.HUD_H - 1, config.INTERNAL_W, 1))

    lives_colour = config.BAD if world.lives <= 5 else config.WHITE
    text(surface, f"LIVES {world.lives}", 6, 5, lives_colour, size=13)
    text(surface, f"GOLD {world.gold}", 82, 5, config.GOLD, size=13)
    stage = text(
        surface,
        f"{world.level.name}  ({run.map_number}/{run.maps_total})",
        158,
        5,
        config.GREY,
        size=13,
    )

    _draw_difficulty(surface, difficulty, stage.right + 6)

    wave_label = f"WAVE {world.wave_number}/{world.waves_total}"
    text(surface, wave_label, WAVE_X, 5, config.WHITE, size=13)

    _draw_next_wave(surface, world)


def _draw_difficulty(surface: pygame.Surface, difficulty, x: int) -> None:
    """A tag beside the stage name, shown only when it is not the default.

    Not shown on Normal on purpose, the same way a health bar only appears once
    something has been hurt: the tag is there to say the numbers on this screen
    are not the ones the game is described by, and on Normal they are.

    Positioned from the rect `renderer.text` returns for the stage name rather
    than from a constant, and dropped entirely if it would reach the wave
    counter -- stage names vary in length by a factor of three, so a fixed
    column would either overlap on the long ones or float on the short ones.
    """
    if difficulty is None or difficulty.is_default:
        return
    label = difficulty.name.upper()
    if x + len(label) * 6 > WAVE_X:
        return
    colour = config.GOOD if difficulty.is_easier else config.BAD
    text(surface, label, x, 5, colour, size=13)


def _draw_next_wave(surface: pygame.Surface, world: World) -> None:
    """A bar that means two different things, labelled so it is obvious which.

    During a wave it fills as the wave is released; between waves it drains
    toward the next one arriving. Same bar, because it always answers the same
    question -- how much of this is left.
    """
    bar = pygame.Rect(config.INTERNAL_W - 58, 6, 50, 7)
    pygame.draw.rect(surface, config.DARK, bar)

    if world.all_waves_sent:
        text(surface, "LAST", bar.x + 12, 5, config.GOOD, size=12)
        return

    if world.wave_running and world.schedule is not None:
        fraction = world.schedule.progress()
        colour = config.BAD
    else:
        fraction = 1.0 - (world.interwave / INTERWAVE_TICKS)
        colour = config.GOOD

    filled = max(1, int(bar.width * max(0.0, min(1.0, fraction))))
    pygame.draw.rect(surface, colour, (bar.x, bar.y, filled, bar.height))
    pygame.draw.rect(surface, config.GREY, bar, width=1)


def draw_palette(
    surface: pygame.Surface,
    world: World,
    selected: str | None,
    tower_types: dict[str, TowerType],
) -> None:
    """The bottom strip: six build cards."""
    top = config.INTERNAL_H - config.PALETTE_H
    pygame.draw.rect(surface, config.PANEL, (0, top, config.INTERNAL_W, config.PALETTE_H))
    pygame.draw.rect(surface, config.DARK, (0, top, config.INTERNAL_W, 1))

    for index, (rect, tower_id) in enumerate(zip(card_rects(), CARD_ORDER)):
        tower_type = tower_types.get(tower_id)
        if tower_type is None:
            continue

        affordable = world.gold >= tower_type.build_cost
        chosen = tower_id == selected

        pygame.draw.rect(surface, config.DARK if affordable else config.PANEL, rect)
        pygame.draw.rect(
            surface,
            config.ACCENT if chosen else (config.GREY if affordable else config.DARK),
            rect,
            width=1,
        )

        name_colour = config.WHITE if affordable else config.GREY
        cost_colour = config.GOLD if affordable else config.GREY

        text(surface, f"{index + 1} {tower_type.name}", rect.x + 4, rect.y + 3, name_colour, 13)
        text(surface, str(tower_type.build_cost), rect.right - 20, rect.y + 3, cost_colour, 13)
        text(surface, tower_type.blurb, rect.x + 4, rect.y + 14, config.GREY, 11)


def draw_message(surface: pygame.Surface, message: str, ticks_left: int) -> None:
    """The refusal line, just above the palette.

    Refusals are shown rather than swallowed because a build that silently does
    nothing reads as a broken game -- see `economy.py`, which is where the words
    come from.
    """
    if ticks_left <= 0 or not message:
        return
    y = config.INTERNAL_H - config.PALETTE_H - 12
    text(surface, message, config.INTERNAL_W // 2, y, config.BAD, size=13, centred=True)


def draw_banner(surface: pygame.Surface, title: str, subtitle: str = "") -> None:
    """The full-width overlay for won, lost, and paused."""
    veil = pygame.Surface((config.INTERNAL_W, config.INTERNAL_H), pygame.SRCALPHA)
    veil.fill((8, 9, 12, 190))
    surface.blit(veil, (0, 0))

    text(surface, title, config.INTERNAL_W // 2, config.INTERNAL_H // 2 - 16,
         config.WHITE, size=32, centred=True)
    if subtitle:
        text(surface, subtitle, config.INTERNAL_W // 2, config.INTERNAL_H // 2 + 12,
             config.GREY, size=14, centred=True)
