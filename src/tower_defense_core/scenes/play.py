"""The scene you actually play: input in, commands out, board on screen.

This is the only module that knows a mouse exists. Everything it learns from one
gets turned into a `Command` and handed to the sim, which is why the sim can be
driven identically by a test, by a balance bot, and by a hand on a keyboard.

**At most one command per tick**, matching `command.Command`'s contract. Input
arrives on frames and the sim runs on ticks, and a frame at 30fps covers two of
them -- so a click is stashed in `self._pending` and spent on the next tick
rather than replayed on both.
"""

from __future__ import annotations

from typing import Optional

import pygame

from .. import config
from ..game import autoplay, command
from ..game.command import Command
from ..game.creeps import CreepType
from ..game.events import EventKind
from ..game.run import Run, RunOutcome
from ..game.sim import Accumulator
from ..game.targeting import next_policy
from ..game.towers import TowerType
from ..render import build_overlay, hud
from ..render.atlas import Atlas
from ..render.camera import Camera
from ..render.effects import Effects
from ..render.renderer import Renderer
from .base import Scene

#: How long a refusal stays on screen.
MESSAGE_TICKS = 100

#: Number keys to build cards.
NUMBER_KEYS = {
    pygame.K_1: 0,
    pygame.K_2: 1,
    pygame.K_3: 2,
    pygame.K_4: 3,
    pygame.K_5: 4,
    pygame.K_6: 5,
}

#: Keys that buy a level on one track of the hovered tower. Deliberately not the
#: number keys, which already mean "pick a tower to build" -- a key that means
#: two things depending on what the cursor is over is a key that spends gold by
#: accident.
TRACK_KEYS = {
    pygame.K_d: "damage",
    pygame.K_f: "speed",
    pygame.K_g: "spread",
}


class PlayScene(Scene):
    def __init__(
        self,
        campaign,
        tower_types: dict[str, TowerType],
        creep_types: dict[str, CreepType],
        atlas: Atlas,
        seed: int = 0,
        start_index: int = 0,
        effects_on: bool = True,
        autoplay_bot: autoplay.Bot | None = None,
        difficulty=None,
        menu=None,
    ) -> None:
        self.campaign = campaign
        self.tower_types = tower_types
        self.creep_types = creep_types
        self.atlas = atlas
        self.seed = seed
        self.start_index = start_index
        self.effects_on = effects_on
        #: The tier this campaign was scaled by, carried for the label alone --
        #: the scaling already happened, in `MenuScene.start_at`, and nothing
        #: below this line reads it except the HUD and the end banner.
        self.difficulty = difficulty
        #: The menu that made this scene, or None when there was none (a tool
        #: driving `PlayScene` directly). Escape returns *it* rather than a fresh
        #: one, because it holds the only untransformed copy of the campaign --
        #: rebuilding a menu from `self.campaign` would let the next difficulty
        #: be applied on top of this one.
        self.menu = menu
        #: Set by `--watch`. The bot supplies the command the player otherwise
        #: would, through exactly the same field, so watching it play and
        #: playing are the same code path.
        self.bot = autoplay_bot

        self.renderer = Renderer(atlas)
        self.accumulator = Accumulator()

        self._new_run()

    def _new_run(self) -> None:
        self.run = Run(
            self.campaign,
            self.tower_types,
            self.creep_types,
            seed=self.seed,
            start_index=self.start_index,
        )
        self.effects = Effects(enabled=self.effects_on, seed=self.seed)
        self.camera = self._camera_for(self.run.world)
        self._map_shown = self.run.map_index

        self.selected: str | None = hud.CARD_ORDER[0]
        self.hover_tile: tuple[int, int] | None = None
        self._pending: Command = command.NOTHING
        self.message = ""
        self.message_ticks = 0
        self.paused = False

    def _camera_for(self, world) -> Camera:
        width, height = world.level.pixel_size
        return Camera.centred(width, height)

    # --- input ---------------------------------------------------------------
    def handle_event(self, event: pygame.event.Event) -> Optional[Scene]:
        if event.type == pygame.KEYDOWN:
            return self._on_key(event)
        if event.type == pygame.MOUSEMOTION:
            self._on_motion(event.pos)
        elif event.type == pygame.MOUSEBUTTONDOWN:
            self._on_click(event.pos, event.button)
        return None

    def _on_key(self, event: pygame.event.Event) -> Optional[Scene]:
        if event.key == pygame.K_ESCAPE:
            # The menu that made this scene, not a new one -- see `self.menu`.
            # With no menu behind it (a tool driving PlayScene directly) there is
            # nothing to go back to, so Escape does nothing rather than
            # inventing a title screen over transformed content.
            return self.menu
        if event.key == pygame.K_r:
            self._new_run()
            return None
        if event.key == pygame.K_p:
            self.paused = not self.paused
            return None
        if event.key in NUMBER_KEYS:
            index = NUMBER_KEYS[event.key]
            if index < len(hud.CARD_ORDER):
                self.selected = hud.CARD_ORDER[index]
            return None
        if event.key == pygame.K_SPACE:
            self._queue(command.start_wave())
            return None

        if self.hover_tile is None:
            return None
        if event.key == pygame.K_u:
            # The cheapest track. Still here because it is what a player who has
            # not read the inspector reaches for.
            self._queue(command.upgrade(self.hover_tile))
        elif event.key in TRACK_KEYS:
            self._queue(command.upgrade(self.hover_tile, TRACK_KEYS[event.key]))
        elif event.key == pygame.K_s:
            self._queue(command.sell(self.hover_tile))
        elif event.key == pygame.K_t:
            tower = self.run.world.tower_at(self.hover_tile)
            if tower is not None:
                self._queue(
                    command.set_policy(self.hover_tile, next_policy(tower.target_policy))
                )
        return None

    def _on_motion(self, window_pos: tuple[int, int]) -> None:
        self.hover_tile = self._tile_under(window_pos)

    def _on_click(self, window_pos: tuple[int, int], button: int) -> None:
        sx, sy = self.to_internal(window_pos)

        card = hud.card_at(sx, sy)
        if card is not None:
            self.selected = card
            return

        if button == 1 and self._clicked_upgrade_row(sx, sy):
            return

        tile = self._tile_under(window_pos)
        if tile is None:
            return

        if button == 3:
            # Right click sells. A destructive action on the button nobody
            # presses by accident.
            self._queue(command.sell(tile))
        elif button == 1:
            if self.run.world.tower_at(tile) is not None:
                self._queue(command.upgrade(tile))
            elif self.selected:
                self._queue(command.build(tile, self.selected))

    def _clicked_upgrade_row(self, sx: int, sy: int) -> bool:
        """Buy a track if the click landed on one of the inspector's rows.

        Tested against `self.hover_tile` because that is the tower the panel on
        screen belongs to -- the panel is drawn *beside* its tile, so the tile
        under the cursor at that moment is somebody else's.
        """
        if self.hover_tile is None or self.run.is_over:
            return False
        if self.run.world.tower_at(self.hover_tile) is None:
            return False

        rows = build_overlay.track_rows(self.camera, self.hover_tile)
        for track, rect in rows.items():
            if rect.collidepoint(sx, sy):
                self._queue(command.upgrade(self.hover_tile, track))
                return True
        return False

    def _tile_under(self, window_pos: tuple[int, int]) -> tuple[int, int] | None:
        sx, sy = self.to_internal(window_pos)
        map_w, map_h = self.run.world.level.pixel_size
        if not self.camera.is_over_map(sx, sy, map_w, map_h):
            return None
        return self.camera.screen_to_tile(sx, sy)

    def _queue(self, cmd: Command) -> None:
        """Stash a command for the next tick.

        Overwrites rather than queues: two clicks inside one frame is a
        double-click, and honouring both would spend gold the player only meant
        to spend once.
        """
        self._pending = cmd

    # --- the loop ------------------------------------------------------------
    def update(self, elapsed_seconds: float) -> Optional[Scene]:
        if self.paused or self.run.is_over:
            # Effects still tick over on a finished map so the last damage
            # numbers finish their drift rather than freezing mid-air.
            self.effects.update()
            return None

        for _ in range(self.accumulator.ticks_for(elapsed_seconds)):
            cmd = self._pending
            self._pending = command.NOTHING
            if self.bot is not None and cmd.is_nothing:
                cmd = self.bot.decide(self.run.world)

            before = self.run.map_index
            self.run.step(cmd)
            self._consume_events()

            if self.run.map_index != before:
                # New map: new camera, and drop the numbers still drifting over
                # the map that just ended.
                self.camera = self._camera_for(self.run.world)
                self.effects.clear()

            self.effects.update()
            if self.run.is_over:
                break
        return None

    def _consume_events(self) -> None:
        events = self.run.world.drain_events()
        self.effects.absorb(events)
        for event in events:
            if event.kind is EventKind.REFUSED:
                self.message = event.reason
                self.message_ticks = MESSAGE_TICKS
        if self.message_ticks > 0:
            self.message_ticks -= 1

    # --- drawing -------------------------------------------------------------
    def draw(self, surface: pygame.Surface) -> None:
        surface.fill(config.BLACK)
        world = self.run.world

        shake_x, shake_y = self.effects.shake_offset()
        camera = self.camera.shaken(shake_x, shake_y)

        self.renderer.draw_world(surface, world, camera, self.effects)
        self._draw_overlay(surface, world, camera)

        hud.draw_status(surface, self.run, world, self.difficulty)
        hud.draw_palette(surface, world, self.selected, self.tower_types)
        hud.draw_message(surface, self.message, self.message_ticks)

        self._draw_banner(surface)

    def _draw_overlay(self, surface: pygame.Surface, world, camera: Camera) -> None:
        if self.hover_tile is None or self.run.is_over:
            return
        if world.tower_at(self.hover_tile) is not None:
            # The *unshaken* camera, unlike everything else drawn this frame.
            # The inspector's rows are buttons, and a button that moves between
            # being seen and being clicked is a button that spends gold on the
            # wrong track.
            build_overlay.draw_inspector(surface, world, self.camera, self.hover_tile)
        elif self.selected and self.selected in self.tower_types:
            build_overlay.draw_ghost(
                surface, world, camera, self.hover_tile, self.tower_types[self.selected]
            )

    def _draw_banner(self, surface: pygame.Surface) -> None:
        # The end screen names the difficulty even on Normal, unlike the HUD tag.
        # A finished run is a result, and a result that does not say what it was
        # played on cannot be compared with anything.
        tier = f" on {self.difficulty.name}" if self.difficulty is not None else ""

        if self.paused:
            hud.draw_banner(surface, "PAUSED", "P to resume")
        elif self.run.outcome is RunOutcome.WON:
            seconds = self.run.total_ticks / config.TICKS_PER_SEC
            hud.draw_banner(
                surface,
                "HELD",
                f"{self.run.lives} lives left{tier}, {seconds:.0f}s"
                "  --  R to run it again",
            )
        elif self.run.outcome is RunOutcome.LOST:
            hud.draw_banner(
                surface,
                "OVERRUN",
                f"{self.run.world.level.name}{tier}, wave "
                f"{self.run.world.wave_number}  --  R to start over",
            )
