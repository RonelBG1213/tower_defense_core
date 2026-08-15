"""Where the game currently sits, measured rather than guessed at.

Runs three bots over many seeds and prints what happens. Three brackets, because
they fail independently and a suite of nothing but "must win" cannot tell a
balanced game from a game with no enemies in it:

    reference   must clear the campaign on every seed   -- the floor
    greedy      must lose                               -- the ceiling
    idle        must lose almost immediately            -- the sanity check

Two scopes, because they also fail independently. A campaign can be unwinnable
while every map is fine played alone (the between-map heal is too small), and
every map can be fine while the campaign never gets tense (the heal is too
large). Both are printed.

**The ceiling moves with the difficulty and the floor does not.** The greedy bot
is allowed to clear a tier easier than the identity -- a wall of the cheapest
tower surviving is what Easy *means*, and failing on it would be reporting the
design working. The reference bot must clear every tier including the hardest:
a difficulty nothing can be proven to finish is not a difficulty, it is untested
content, and that requirement is what caps how hard Hard is allowed to be.

Three tiers that are each individually inside their brackets can still fail to
be *ordered*, which no per-tier check can see. Sweeping more than one adds that
check across them.

    python tools/balance.py
    python tools/balance.py --seeds 24
    python tools/balance.py --difficulty hard  # one tier, in a third of the time
    python tools/balance.py --stages 11-15     # one act, in a fifth of the time
"""

from __future__ import annotations

import argparse
import statistics
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from tower_defense_core import config  # noqa: E402
from tower_defense_core.core import campaign_io  # noqa: E402
from tower_defense_core.core.campaign import Campaign  # noqa: E402
from tower_defense_core.game import autoplay  # noqa: E402
from tower_defense_core.game.creeps import load_creeps  # noqa: E402
from tower_defense_core.game.difficulty import (  # noqa: E402
    DEFAULT_ID,
    Difficulty,
    load_difficulties,
)
from tower_defense_core.game.run import Run, RunOutcome  # noqa: E402
from tower_defense_core.game.towers import load_towers  # noqa: E402

DEFAULT_SEEDS = 8


@dataclass
class Result:
    won: bool
    ticks: int
    lives_left: int
    #: 1-based map the run ended on. For a loss, where it fell over.
    reached_map: int
    reached_wave: int

    @property
    def seconds(self) -> float:
        return self.ticks / config.TICKS_PER_SEC


def play_one(campaign: Campaign, towers, creeps, bot: autoplay.Bot, seed: int) -> Result:
    # The seed reaches the bot as well as the world, and in practice only the
    # bot does anything with it -- see the note at the top of game/autoplay.py.
    run = Run(campaign, towers, creeps, seed=seed)
    try:
        autoplay.play(run, bot)
    except AssertionError as exc:
        # A run that will not finish is a bug, not a balance reading. Say so
        # loudly rather than folding it into the win rate as a loss.
        print(f"  !! seed {seed}: {exc}", file=sys.stderr)
        return Result(False, run.total_ticks, run.lives, run.map_number, run.world.wave_number)

    return Result(
        won=run.outcome is RunOutcome.WON,
        ticks=run.total_ticks,
        lives_left=run.lives,
        reached_map=run.map_number,
        reached_wave=run.world.wave_number,
    )


def sweep(campaign: Campaign, towers, creeps, bot_factory, seeds: int) -> list[Result]:
    return [
        play_one(campaign, towers, creeps, bot_factory(seed), seed)
        for seed in range(seeds)
    ]


def summarise(label: str, results: list[Result], seeds: int) -> str:
    wins = sum(1 for r in results if r.won)
    seconds = [r.seconds for r in results]

    detail = f"{statistics.mean(seconds):5.0f}s"
    if wins:
        # Over the runs that *won*. Folding losses in reports "worst finish 0
        # lives", which is not a narrow win -- it is a defeat wearing one.
        detail += f"  worst finish {min(r.lives_left for r in results if r.won)} lives"
    if wins < len(results):
        # Where the losses died is the interesting number -- falling over on
        # stage 18 wave 9 is a very different game from stage 1 wave 2.
        losses = [r for r in results if not r.won]
        worst = max(losses, key=lambda r: (r.reached_map, r.reached_wave))
        detail += f"  furthest loss map {worst.reached_map} wave {worst.reached_wave}"

    return f"  {label:<12} {wins}/{seeds}   {detail}"


def single_maps(campaign: Campaign, towers, creeps, seeds: int) -> list[tuple[str, int]]:
    """Each map alone, entered at full lives. Isolates map difficulty from carry-over."""
    rows = []
    for index, level in enumerate(campaign.maps):
        solo = Campaign(maps=(level,), heal_per_map=campaign.heal_per_map)
        wins = sum(
            1
            for seed in range(seeds)
            if play_one(solo, towers, creeps, autoplay.Reference(seed), seed).won
        )
        rows.append((level.name, wins))
    return rows


@dataclass
class TierResult:
    """One difficulty's three sweeps, kept together so they can be compared."""

    tier: Difficulty
    reference: list[Result]
    greedy: list[Result]
    idle: list[Result]

    @property
    def reference_wins(self) -> int:
        return sum(1 for r in self.reference if r.won)

    @property
    def worst_finish(self) -> int:
        """Lives left by the narrowest *winning* reference run.

        Losses excluded: folding them in reports "worst finish 0 lives", which
        is not a narrow win but a defeat wearing one.
        """
        return min((r.lives_left for r in self.reference if r.won), default=0)

    @property
    def greedy_reach(self) -> tuple[int, int]:
        """How far the greedy bot got, as (stage, wave). A won run counts as
        past the end, so "greedy cleared it" sorts above any loss."""
        return max(
            (999, 999) if r.won else (r.reached_map, r.reached_wave)
            for r in self.greedy
        )


def sweep_tier(
    tier: Difficulty, campaign: Campaign, towers, creeps, seeds: int
) -> TierResult:
    """All three bots over one difficulty.

    The tier is applied here rather than by the caller so that every sweep is
    built from the same untransformed campaign -- scaling an already-scaled
    campaign silently produces a fourth difficulty nobody designed.
    """
    scaled, scaled_creeps = tier.apply(campaign, creeps)
    return TierResult(
        tier=tier,
        reference=sweep(scaled, towers, scaled_creeps, autoplay.Reference, seeds),
        # Greedy and Idle have nothing to vary -- one builds the same tower on
        # every plot and the other builds nothing -- so their seed is accepted
        # and ignored.
        greedy=sweep(scaled, towers, scaled_creeps, lambda seed: autoplay.Greedy(), seeds),
        idle=sweep(scaled, towers, scaled_creeps, lambda seed: autoplay.Idle(), seeds),
    )


def bracket_failures(result: TierResult, seeds: int) -> list[str]:
    """Which of this tier's three brackets it broke, if any."""
    tier = result.tier
    failures = []
    if result.reference_wins != seeds:
        failures.append(
            f"{tier.name}: the reference bot lost "
            f"{seeds - result.reference_wins} of {seeds} runs"
        )
    if any(r.won for r in result.greedy) and not tier.is_easier:
        # Allowed on a tier easier than the identity, and only there. "A wall of
        # the cheapest tower survives it" is what an easy difficulty is for, and
        # reporting that as a broken bracket is reporting the design working.
        failures.append(
            f"{tier.name}: the greedy bot won -- spamming the cheapest tower "
            "should not work above the easiest tier"
        )
    if any(r.won for r in result.idle):
        failures.append(f"{tier.name}: the idle bot won -- something is wrong with the waves")
    return failures


def ordering_failures(results: list[TierResult]) -> list[str]:
    """Whether the tiers are actually ordered, hardest last.

    The failure no per-tier bracket can see: three difficulties each sitting
    comfortably inside their own brackets, and Hard easier than Normal. Measured
    on two independent things -- how much the reference bot has left at the end,
    and how far the greedy bot gets -- because either alone can stay flat while
    the tier genuinely moved.
    """
    failures = []
    for earlier, later in zip(results, results[1:]):
        if earlier.worst_finish < later.worst_finish:
            failures.append(
                f"{later.tier.name} leaves the reference bot more lives "
                f"({later.worst_finish}) than {earlier.tier.name} does "
                f"({earlier.worst_finish}) -- the tiers are not ordered"
            )
        if earlier.greedy_reach < later.greedy_reach:
            failures.append(
                f"the greedy bot gets further on {later.tier.name} "
                f"{later.greedy_reach} than on {earlier.tier.name} "
                f"{earlier.greedy_reach} -- the tiers are not ordered"
            )
    return failures


def chosen_tiers(difficulties: dict[str, Difficulty], wanted: str) -> list[Difficulty]:
    if wanted == "all":
        return list(difficulties.values())
    return [difficulties[wanted]]


def slice_campaign(campaign: Campaign, spec: str) -> Campaign:
    """`11-15` or `7` -- the stages to sweep, 1-based and inclusive.

    Twenty stages at eight seeds is a long sweep, and most tuning is aimed at
    one act. The slice is played as a campaign in its own right, so the lives
    carried into stage 11 are the ones stage 11 issues rather than whatever ten
    stages of damage would have left -- exactly the caveat `--map` carries, and
    worth the same suspicion.
    """
    first, _, last = spec.partition("-")
    start = int(first) - 1
    stop = int(last) if last else int(first)
    chosen = campaign.maps[start:stop]
    if not chosen:
        raise ValueError(f"--stages {spec} selects nothing of {len(campaign)} stages")
    return Campaign(maps=chosen, heal_per_map=campaign.heal_per_map)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Where the game sits")
    parser.add_argument("--seeds", type=int, default=DEFAULT_SEEDS)
    parser.add_argument(
        "--quiet", action="store_true", help="brackets only, skip the per-stage table"
    )
    parser.add_argument(
        "--difficulty",
        default="all",
        help="which tier to sweep, or 'all' (the default). Sweeping more than "
        "one also checks that they are ordered",
    )
    parser.add_argument(
        "--stages",
        help="sweep only these stages, e.g. 11-15. Played as a campaign of their "
        "own, so the carry-over is not the one a full run would give you",
    )
    args = parser.parse_args(argv)

    try:
        campaign = campaign_io.load(config.LEVELS_DIR / "campaign.json")
    except campaign_io.CampaignFormatError as exc:
        print(str(exc), file=sys.stderr)
        return 1

    if args.stages:
        try:
            campaign = slice_campaign(campaign, args.stages)
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 1

    towers = load_towers(config.TOWERS_DATA)
    creeps = load_creeps(config.CREEPS_DATA)
    difficulties = load_difficulties(config.DIFFICULTY_DATA)
    seeds = args.seeds

    if args.difficulty != "all" and args.difficulty not in difficulties:
        known = ", ".join(list(difficulties) + ["all"])
        print(f"--difficulty must be one of: {known}", file=sys.stderr)
        return 1
    tiers = chosen_tiers(difficulties, args.difficulty)

    scope = f" ({args.stages})" if args.stages else ""
    print(
        f"{len(campaign)} stages{scope}, "
        f"{seeds} seed{'' if seeds == 1 else 's'} each, "
        f"{len(tiers)} difficult{'y' if len(tiers) == 1 else 'ies'}\n"
    )

    failures: list[str] = []
    results = []
    for tier in tiers:
        result = sweep_tier(tier, campaign, towers, creeps, seeds)
        results.append(result)
        failures.extend(bracket_failures(result, seeds))

        greedy_bracket = "may win" if tier.is_easier else f"0/{seeds}"
        print(f"{tier.name} -- whole campaign, lives carrying")
        print(summarise("reference", result.reference, seeds), "  <- must be", f"{seeds}/{seeds}")
        print(summarise("greedy", result.greedy, seeds), "  <- must be", greedy_bracket)
        print(summarise("idle", result.idle, seeds), "  <- must be", f"0/{seeds}")
        print()

    if len(results) > 1:
        failures.extend(ordering_failures(results))
        print("ordered hardest-last")
        for result in results:
            print(
                f"  {result.tier.name:<12} reference finishes on "
                f"{result.worst_finish:2d} lives   greedy reaches stage "
                f"{result.greedy_reach[0]}"
            )
        print()

    if not args.quiet:
        # One tier's table, because the per-stage scope asks about stage design
        # rather than about difficulty -- and twenty stages times three tiers is
        # sixty campaigns for an answer that does not change shape.
        table = next((r.tier for r in results if r.tier.id == DEFAULT_ID), results[0].tier)
        scaled, scaled_creeps = table.apply(campaign, creeps)
        print(f"each stage alone on {table.name}, entered at full lives")
        for name, wins in single_maps(scaled, towers, scaled_creeps, seeds):
            flag = "" if wins == seeds else "   <- FAILS"
            print(f"  {name:<20} {wins}/{seeds}{flag}")
        print()
    if failures and args.stages:
        # The brackets are claims about the *whole* campaign. A slice of the
        # early acts is supposed to be survivable with a wall of arrows -- that
        # is what "arrows carry you a long way and then stop" means -- so say so
        # rather than reporting the design working as a broken bracket.
        print(f"on stages {args.stages} only, which the brackets do not describe:")
        for failure in failures:
            print(f"  - {failure}")
        print("\nRun without --stages before believing any of it.")
        return 1

    if failures:
        print("BRACKET BROKEN:")
        for failure in failures:
            print(f"  - {failure}")
        print(
            "\nReach for creep count and wave spacing first (tools/make_level.py), then "
            "tower cost, then damage. Raising damage makes one leak lethal, which is a "
            "harsher game rather than a tighter one."
        )
        return 1

    if len(results) > 1:
        print("all three brackets hold on every difficulty, and they are ordered")
    else:
        print(f"all three brackets hold on {results[0].tier.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
