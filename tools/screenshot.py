"""Renders a scene headlessly and writes it to a PNG.

The point is to be able to look at the game without playing it -- in a terminal,
over SSH, or from a test that wants to prove a frame still draws. It drives the
real `PlayScene` through the real `Run`, so what comes out is what the window
would show, not an approximation of it.

    python tools/screenshot.py menu out.png
    python tools/screenshot.py play out.png
    python tools/screenshot.py play out.png --map 12 --ticks 1800
    python tools/screenshot.py play out.png --ticks 3000 --hover 8,5
    python tools/screenshot.py play out.png --difficulty hard --map 12
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame  # noqa: E402

from tower_defense_core import config  # noqa: E402
from tower_defense_core.core import campaign_io  # noqa: E402
from tower_defense_core.game import autoplay  # noqa: E402
from tower_defense_core.game.creeps import load_creeps  # noqa: E402
from tower_defense_core.game.difficulty import load_difficulties  # noqa: E402
from tower_defense_core.game.towers import load_towers  # noqa: E402
from tower_defense_core.render.atlas import MissingAtlasError, load as load_atlas  # noqa: E402
from tower_defense_core.scenes.menu import MenuScene  # noqa: E402


def parse_args(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Render a scene to a PNG, headlessly")
    parser.add_argument("scene", choices=("menu", "play"))
    parser.add_argument("out", type=Path)
    parser.add_argument("--map", type=int, default=1, help="which map (1-based)")
    parser.add_argument(
        "--ticks",
        type=int,
        default=900,
        help="simulate this many ticks before drawing, with the reference bot playing",
    )
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument(
        "--difficulty", default="", help="easy, normal or hard; normal otherwise"
    )
    parser.add_argument(
        "--hover",
        default="",
        help="tile to put the cursor over, as x,y -- shows the build ghost or inspector",
    )
    parser.add_argument(
        "--scale", type=int, default=2, help="whole-number upscale for the output PNG"
    )
    return parser.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    pygame.init()
    # A real display, dummy-driven. Some surfaces refuse to convert without one,
    # and the point of this tool is to exercise the same path the game does.
    pygame.display.set_mode((config.WINDOW_W, config.WINDOW_H))

    try:
        campaign = campaign_io.load(config.LEVELS_DIR / "campaign.json")
    except campaign_io.CampaignFormatError as exc:
        print(str(exc), file=sys.stderr)
        return 1

    try:
        atlas = load_atlas()
    except MissingAtlasError as exc:
        print(str(exc), file=sys.stderr)
        return 1

    tower_types = load_towers(config.TOWERS_DATA)
    creep_types = load_creeps(config.CREEPS_DATA)

    if not 1 <= args.map <= len(campaign):
        print(f"--map must be between 1 and {len(campaign)}", file=sys.stderr)
        return 1

    menu = MenuScene(
        campaign,
        tower_types,
        creep_types,
        atlas,
        seed=args.seed,
        difficulties=load_difficulties(config.DIFFICULTY_DATA),
        difficulty_id=args.difficulty,
    )
    scene = menu if args.scene == "menu" else menu.start_at(args.map - 1)

    if args.scene == "play":
        bot = autoplay.Reference()
        for _ in range(args.ticks):
            if scene.run.is_over:
                break
            scene.run.step(bot.decide(scene.run.world))
            scene._consume_events()
            scene.effects.update()

        if args.hover:
            x, y = (int(part) for part in args.hover.split(","))
            scene.hover_tile = (x, y)

    surface = pygame.Surface((config.INTERNAL_W, config.INTERNAL_H))
    scene.draw(surface)

    if args.scale > 1:
        surface = pygame.transform.scale(
            surface,
            (config.INTERNAL_W * args.scale, config.INTERNAL_H * args.scale),
        )

    args.out.parent.mkdir(parents=True, exist_ok=True)
    pygame.image.save(surface, str(args.out))
    pygame.quit()

    if args.scene == "play":
        world = scene.run.world
        print(
            f"wrote {args.out}  --  {world.level.name}, wave {world.wave_number}/"
            f"{world.waves_total}, {world.lives} lives, {world.gold} gold, "
            f"{len(world.towers)} towers, {len(world.creeps)} creeps"
        )
    else:
        print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
