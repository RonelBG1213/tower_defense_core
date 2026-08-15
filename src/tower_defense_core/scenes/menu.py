"""The title screen: the controls list, and where a difficulty is chosen.

This scene owns **the only untransformed copy of the campaign and the
bestiary**. A difficulty is a pure transform of that pair (`game/difficulty.py`)
and `start_at` is the single place it is applied, so switching from Hard to Easy
on this screen re-derives Easy from the original numbers rather than layering
Easy over Hard -- which would be a fourth difficulty nobody designed and would
look, from the inside, like Easy being oddly punishing.

That is also why `PlayScene` gets handed this scene rather than the pieces to
rebuild one: Escape from a game returns *this* object, still holding the
originals and still remembering what was selected.
"""

from __future__ import annotations

from typing import Optional

import pygame

from .. import config
from ..game.creeps import CreepType
from ..game.difficulty import Difficulty, pick
from ..game.towers import TowerType
from ..render.atlas import Atlas
from ..render.renderer import text
from .base import Scene
from .play import PlayScene

CONTROLS = (
    ("1-6 / click a card", "pick a tower"),
    ("left click a plot", "build it"),
    ("D / F / G", "buy damage, fire rate, spread"),
    ("left click a tower", "buy whichever is cheapest"),
    ("right click / S", "sell"),
    ("T", "cycle its targeting"),
    ("space", "call the next wave in early -- it pays"),
    ("P", "pause     R  restart     Esc  back here"),
)

#: The difficulty chips. Wide enough for the longest name and blurb in
#: data/difficulty.json at 11px -- if one starts running off the end, shorten
#: the blurb rather than the chip, because all of them have to stay side by side
#: to be comparable.
CHIP_W = 108
CHIP_H = 22
CHIP_GAP = 8
CHIP_Y = 100

#: Number keys pick a difficulty here. They mean something else entirely in
#: `PlayScene`, which is fine -- these two screens share no input at all.
CHIP_KEYS = {pygame.K_1: 0, pygame.K_2: 1, pygame.K_3: 2, pygame.K_4: 3}

#: Keys that move the selection instead of starting the game. Everything else
#: still starts it, so "press anything to begin" stays very nearly true.
_LEFT = (pygame.K_LEFT, pygame.K_a)
_RIGHT = (pygame.K_RIGHT, pygame.K_d)


def chip_rects(count: int) -> list[pygame.Rect]:
    """Where the difficulty chips are. The one source drawing and clicking share.

    The same arrangement `hud.card_rects` and `build_overlay.track_rows` use, for
    the same reason: a button drawn in one place and hit-tested in another comes
    apart the first time the layout is nudged.
    """
    total = count * CHIP_W + (count - 1) * CHIP_GAP
    left = (config.INTERNAL_W - total) // 2
    return [
        pygame.Rect(left + index * (CHIP_W + CHIP_GAP), CHIP_Y, CHIP_W, CHIP_H)
        for index in range(count)
    ]


class MenuScene(Scene):
    def __init__(
        self,
        campaign,
        tower_types: dict[str, TowerType],
        creep_types: dict[str, CreepType],
        atlas: Atlas,
        seed: int = 0,
        difficulties: dict[str, Difficulty] | None = None,
        difficulty_id: str = "",
    ) -> None:
        self.campaign = campaign
        self.tower_types = tower_types
        self.creep_types = creep_types
        self.atlas = atlas
        self.seed = seed

        #: Empty is legitimate -- a test or a tool may not care about
        #: difficulties, and a menu with no tiers to choose between simply draws
        #: no chips and plays the campaign as written.
        self.difficulties = difficulties or {}
        self.tiers = list(self.difficulties.values())
        self.selected = self._index_of(difficulty_id)

    def _index_of(self, difficulty_id: str) -> int:
        if not self.tiers:
            return 0
        chosen = pick(self.difficulties, difficulty_id)
        return self.tiers.index(chosen)

    @property
    def difficulty(self) -> Difficulty | None:
        return self.tiers[self.selected] if self.tiers else None

    def start_at(self, index: int = 0, **kwargs) -> PlayScene:
        """The one way into the game, and the one place a difficulty is applied.

        `main.py --map` comes through here too, so a jumped-to stage gets exactly
        the setup a normal start does -- including its difficulty's lives, which
        is why `--map 12` on Hard is a different stage 12 from `--map 12` on Easy
        rather than the same one with a different label.
        """
        campaign, creep_types = self.campaign, self.creep_types
        tier = self.difficulty
        if tier is not None:
            campaign, creep_types = tier.apply(campaign, creep_types)

        return PlayScene(
            campaign,
            self.tower_types,
            creep_types,
            self.atlas,
            seed=self.seed,
            start_index=index,
            difficulty=tier,
            menu=self,
            **kwargs,
        )

    # --- input ---------------------------------------------------------------
    def handle_event(self, event: pygame.event.Event) -> Optional[Scene]:
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                pygame.event.post(pygame.event.Event(pygame.QUIT))
                return None
            if self._selects(event.key):
                return None
            return self.start_at(0)
        if event.type == pygame.MOUSEBUTTONDOWN:
            if self._clicked_chip(event.pos):
                return None
            return self.start_at(0)
        return None

    def _selects(self, key: int) -> bool:
        """Whether this key moved the selection rather than starting the game."""
        if not self.tiers:
            return False
        if key in _LEFT:
            self.selected = max(0, self.selected - 1)
            return True
        if key in _RIGHT:
            self.selected = min(len(self.tiers) - 1, self.selected + 1)
            return True
        index = CHIP_KEYS.get(key)
        if index is not None and index < len(self.tiers):
            self.selected = index
            return True
        return False

    def _clicked_chip(self, window_pos: tuple[int, int]) -> bool:
        sx, sy = self.to_internal(window_pos)
        for index, rect in enumerate(chip_rects(len(self.tiers))):
            if rect.collidepoint(sx, sy):
                self.selected = index
                return True
        return False

    # --- drawing -------------------------------------------------------------
    def _campaign_line(self) -> str:
        """The arc in one line: where it starts, where it ends, how far that is.

        Naming all twenty stages ran off both sides of the screen, and a list
        nobody can read is worse than a count.
        """
        maps = self.campaign.maps
        if not maps:
            return "no stages"
        if len(maps) == 1:
            return maps[0].name
        return f"{len(maps)} stages -- {maps[0].name} to {maps[-1].name}"

    def draw(self, surface: pygame.Surface) -> None:
        surface.fill(config.PANEL)

        text(surface, "TOWER DEFENSE", config.INTERNAL_W // 2, 30,
             config.WHITE, size=40, centred=True)
        text(surface, "hold the road", config.INTERNAL_W // 2, 62,
             config.ACCENT, size=18, centred=True)

        text(surface, self._campaign_line(), config.INTERNAL_W // 2, 84,
             config.GREY, size=13, centred=True)

        self._draw_chips(surface)

        left = 88
        for index, (keys, what) in enumerate(CONTROLS):
            y = 134 + index * 13
            text(surface, keys, left, y, config.WHITE, size=13)
            text(surface, what, left + 122, y, config.GREY, size=13)

        text(surface, self._start_line(), config.INTERNAL_W // 2,
             config.INTERNAL_H - 22, config.GOOD, size=14, centred=True)

    def _start_line(self) -> str:
        if not self.tiers:
            return "press anything to begin"
        return "left / right choose  --  anything else begins"

    def _draw_chips(self, surface: pygame.Surface) -> None:
        for index, (rect, tier) in enumerate(zip(chip_rects(len(self.tiers)), self.tiers)):
            chosen = index == self.selected
            pygame.draw.rect(surface, config.DARK if chosen else config.PANEL, rect)
            pygame.draw.rect(
                surface, config.ACCENT if chosen else config.DARK, rect, width=1
            )
            text(
                surface,
                f"{index + 1} {tier.name}",
                rect.x + 5,
                rect.y + 3,
                config.WHITE if chosen else config.GREY,
                13,
            )
            text(surface, tier.blurb, rect.x + 5, rect.y + 13, config.GREY, 11)
