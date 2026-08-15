"""Entry point.

    python main.py                play
    python main.py --smoke        pixel-fidelity check, no window
    python main.py --seed 7       play a specific run
    python main.py --map 12       jump to a stage, at that stage's own lives
    python main.py --difficulty hard
    python main.py --watch        let the reference bot play it

Everything interesting lives in src/tower_defense_core/. This file only decides
which of them to start -- and refuses to start any of them on a campaign that
cannot be finished.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Fixed-path tower defense")
    parser.add_argument(
        "--smoke",
        action="store_true",
        help="check that sprites survive the upscale with hard edges, then exit",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=0,
        help="seed for the run; the same seed and the same clicks replay identically",
    )
    parser.add_argument(
        "--map",
        type=int,
        default=1,
        help="start at this map (1-based). For tuning -- you arrive at that map's "
        "own starting lives, so it is not the game a whole campaign gives you",
    )
    parser.add_argument(
        "--difficulty",
        default="",
        help="easy, normal or hard. Chosen on the title screen otherwise",
    )
    parser.add_argument(
        "--watch",
        action="store_true",
        help="let the reference bot play, through the same commands you would issue",
    )
    parser.add_argument(
        "--no-effects",
        action="store_true",
        help="turn off damage numbers, sparks and shake; the game must play identically",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    if args.smoke:
        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
        from tower_defense_core.scenes import smoke

        return smoke.run()

    import pygame

    from tower_defense_core import config
    from tower_defense_core.core import campaign_io
    from tower_defense_core.core.campaign_io import CampaignFormatError
    from tower_defense_core.game import autoplay
    from tower_defense_core.game.creeps import load_creeps
    from tower_defense_core.game.difficulty import load_difficulties
    from tower_defense_core.game.towers import load_towers
    from tower_defense_core.render.atlas import MissingAtlasError, load as load_atlas
    from tower_defense_core.scenes.base import App
    from tower_defense_core.scenes.menu import MenuScene

    try:
        campaign = campaign_io.load(config.LEVELS_DIR / "campaign.json")
    except CampaignFormatError as exc:
        print(str(exc), file=sys.stderr)
        return 1

    try:
        tower_types = load_towers(config.TOWERS_DATA)
        creep_types = load_creeps(config.CREEPS_DATA)
        difficulties = load_difficulties(config.DIFFICULTY_DATA)
    except (OSError, KeyError, ValueError) as exc:
        print(f"could not read data/: {exc}", file=sys.stderr)
        return 1

    problems = campaign.problems(frozenset(creep_types))
    for tier in difficulties.values():
        # Every difficulty, not only the one being played: a tier that scales a
        # stage's purse below what a board costs is unwinnable on arrival, and
        # finding that out by selecting it on the title screen is finding it out
        # too late.
        problems.extend(tier.problems(campaign, tower_types))
    if problems:
        # Refuse rather than start a campaign that cannot be finished -- possibly
        # three maps after the mistake.
        print("the campaign is not playable:", file=sys.stderr)
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        return 1

    if args.difficulty and args.difficulty not in difficulties:
        known = ", ".join(difficulties)
        print(f"--difficulty must be one of: {known}", file=sys.stderr)
        return 1

    if not 1 <= args.map <= len(campaign):
        print(f"--map must be between 1 and {len(campaign)}", file=sys.stderr)
        return 1

    # The display has to exist before the atlas, so surfaces can be converted to
    # the window's pixel format -- an unconverted blit costs more every frame.
    pygame.init()
    pygame.display.set_mode((config.WINDOW_W, config.WINDOW_H), pygame.RESIZABLE)

    try:
        atlas = load_atlas()
    except MissingAtlasError as exc:
        pygame.quit()
        print(str(exc), file=sys.stderr)
        return 1

    menu = MenuScene(
        campaign,
        tower_types,
        creep_types,
        atlas,
        seed=args.seed,
        difficulties=difficulties,
        difficulty_id=args.difficulty,
    )

    extras = {}
    if args.no_effects:
        extras["effects_on"] = False
    if args.watch:
        extras["autoplay_bot"] = autoplay.Reference()

    if args.map > 1 or args.watch or args.no_effects or args.difficulty:
        # Skip the title screen when the flags say what to do -- the only reason
        # to pass any of them is to look at the thing they select.
        App(menu.start_at(args.map - 1, **extras)).run()
    else:
        App(menu).run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
