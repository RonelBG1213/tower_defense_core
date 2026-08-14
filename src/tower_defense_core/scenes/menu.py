"""The title screen, and the controls list that stops the game needing a manual."""

from __future__ import annotations

from typing import Optional

import pygame

from .. import config
from ..game.creeps import CreepType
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


class MenuScene(Scene):
    def __init__(
        self,
        campaign,
        tower_types: dict[str, TowerType],
        creep_types: dict[str, CreepType],
        atlas: Atlas,
        seed: int = 0,
    ) -> None:
        self.campaign = campaign
        self.tower_types = tower_types
        self.creep_types = creep_types
        self.atlas = atlas
        self.seed = seed

    def start_at(self, index: int = 0, **kwargs) -> PlayScene:
        """The one way into the game. `main.py --map` uses it too, so a jumped-to
        map goes through exactly the setup a normal start does."""
        return PlayScene(
            self.campaign,
            self.tower_types,
            self.creep_types,
            self.atlas,
            seed=self.seed,
            start_index=index,
            **kwargs,
        )

    def handle_event(self, event: pygame.event.Event) -> Optional[Scene]:
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                pygame.event.post(pygame.event.Event(pygame.QUIT))
                return None
            return self.start_at(0)
        if event.type == pygame.MOUSEBUTTONDOWN:
            return self.start_at(0)
        return None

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

        text(surface, "TOWER DEFENSE", config.INTERNAL_W // 2, 34,
             config.WHITE, size=40, centred=True)
        text(surface, "hold the road", config.INTERNAL_W // 2, 66,
             config.ACCENT, size=18, centred=True)

        text(surface, self._campaign_line(), config.INTERNAL_W // 2, 88,
             config.GREY, size=13, centred=True)

        left = 88
        for index, (keys, what) in enumerate(CONTROLS):
            y = 108 + index * 13
            text(surface, keys, left, y, config.WHITE, size=13)
            text(surface, what, left + 122, y, config.GREY, size=13)

        text(surface, "press anything to begin", config.INTERNAL_W // 2,
             config.INTERNAL_H - 26, config.GOOD, size=14, centred=True)
