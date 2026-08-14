"""Bots that play the game through the same seam a player does.

Every one of these produces a `Command` per tick and nothing else, so there is
no way for a bot to do something a hand could not -- no peeking at a wave before
it spawns, no building off a plot, no spending gold it does not have. That is
the entire reason the `Command` seam exists.

Three bots, and the balance tool needs all three because they fail
independently:

* **`Reference`** must clear the campaign on every seed. It is the *floor*: if
  a competent, unhurried player cannot win, the game is unfair.
* **`Greedy`** must lose. It spends everything on the cheapest tower the moment
  it can afford one and never upgrades. It is the *ceiling*: if spamming arrows
  wins, there is no game, only a clicking exercise.
* **`Idle`** must lose almost immediately. A trivial guard against the wave
  data being empty or the leak logic being broken -- a suite where every bracket
  is a "must win" cannot tell a balanced game from a game with no enemies in it.

**What a seed varies is the bot, not the game.** The simulation consults its rng
for nothing -- there is no damage variance and no spawn jitter, so a map plus a
list of commands always resolves the same way. That is deliberate (a tower
defense is a puzzle, and a wave that sometimes leaks teaches nothing), but it
means running one bot over eight seeds would measure the same run eight times.
So the seed goes to the *bot*: it shifts where in the shopping list a run starts
and which of the next free plots it takes, which produces genuinely different
boards. "Eight seeds clear the campaign" therefore means eight different
ordinary defenses held, which is the claim worth making.

None of them are a stand-in for a player. They have perfect information, no
sense of which plots cover the most path, and no reaction to what a wave is made
of. Treat their numbers as a bracket the game must sit inside, not as a verdict
on how it plays.
"""

from __future__ import annotations

import random

from . import command
from .command import Command
from .towers import TRACKS
from .world import World

#: What the reference bot buys, in order, cycling once exhausted. Deliberately a
#: fixed list rather than a reaction to the wave: a bot that counter-picks every
#: wave measures how good the *counters* are, and the bracket is supposed to
#: measure whether an ordinary defense holds.
SHOPPING_LIST = (
    "arrow",
    "arrow",
    "ice",
    "cannon",
    "arrow",
    "poison",
    "laser",
    "ice",
    "cannon",
    "chaos",
    "poison",
    "arrow",
    "laser",
    "cannon",
)

#: Gold kept back rather than spent to the last coin. A bot at zero gold cannot
#: react to anything, and a player never plays that way either.
RESERVE = 8


class Bot:
    """A policy that turns a world into one command per tick."""

    def decide(self, world: World) -> Command:  # pragma: no cover - interface
        raise NotImplementedError


class Idle(Bot):
    """Builds nothing. Must lose."""

    def decide(self, world: World) -> Command:
        # Still calls waves in, so "idle loses" is measured in a handful of
        # seconds rather than in eight interwave gaps of nothing happening.
        if not world.wave_running and not world.all_waves_sent:
            return command.start_wave()
        return command.NOTHING


class Greedy(Bot):
    """Only ever builds the cheapest tower, never upgrades. Must lose.

    The failure it represents is real and common: arrows are the tower you can
    always afford, and armour means a wall of them stops working entirely at
    about the point brutes appear.
    """

    def __init__(self, tower_id: str = "arrow") -> None:
        self.tower_id = tower_id

    def decide(self, world: World) -> Command:
        tower_type = world.tower_types.get(self.tower_id)
        if tower_type is not None and world.gold >= tower_type.build_cost:
            free = _first_free_plot(world)
            if free is not None:
                return command.build(free, self.tower_id)
        if not world.wave_running and not world.all_waves_sent:
            return command.start_wave()
        return command.NOTHING


#: Towers to get down before upgrading anything at all. Below this a board has
#: gaps a wave simply walks through, and no amount of upgrading covers ground.
MINIMUM_BOARD = 4


class Reference(Bot):
    """A competent, unhurried player. Must clear the campaign on every seed.

    Its rule is one line: **once the board is not empty, buy whichever is
    cheaper -- the next tower or the cheapest upgrade on any track.**

    That is worth explaining, because the obvious policy is the wrong one. An
    earlier version filled every plot before upgrading anything, on the
    reasoning that a second tower beats a better version of the first. It does,
    early. But it made the bot *lose more often on maps with more plots*: it
    spread its gold across twenty unimproved towers and never reached a laser
    that could pierce, which is the only thing that kills a warlord. More board
    was strictly worse, which is the sort of result that means the policy is
    wrong rather than the game.

    Buying the cheapest improvement fixes it without any tuning: early on a new
    arrow (18) undercuts every upgrade, so the board fills; later the shopping
    list reaches a laser (55) while an arrow's first speed level is 20, so the
    money goes into depth instead. The crossover falls out of the prices rather
    than out of a threshold someone picked.
    """

    def __init__(self, seed: int = 0, call_early: bool = True) -> None:
        #: Whether to call waves in rather than sit out the gap. On by default:
        #: it is how the game is meant to be played, and it keeps a whole-
        #: campaign measurement to a few seconds of wall clock.
        self.call_early = call_early
        self.rng = random.Random(seed)
        #: Where in the shopping list this run starts. The main thing a seed
        #: changes -- a board that opens with a cannon plays very differently
        #: from one that opens with two arrows, and both must hold.
        self._bought = self.rng.randrange(len(SHOPPING_LIST))

    def decide(self, world: World) -> Command:
        purchase = self._next_purchase(world)
        if purchase is not None:
            return purchase

        if (
            self.call_early
            and not world.wave_running
            and not world.all_waves_sent
            # Only once there is nothing left worth buying. Calling a wave in
            # early with gold still in hand is the mistake this bot must not
            # make, or the bracket measures impatience rather than balance.
            and not self._can_afford_anything(world)
        ):
            return command.start_wave()

        return command.NOTHING

    # --- the decisions -------------------------------------------------------
    # Everything below is side-effect free except `_next_purchase`, which is the
    # only place `_bought` moves. The two options have to be priced before one
    # is chosen, so a `_next_build` that advanced the shopping list just by
    # being asked about would skip a tower every time an upgrade won.

    def _next_purchase(self, world: World) -> Command | None:
        """The cheaper of "another tower" and "a better tower", or nothing."""
        build = self._affordable_build(world)
        upgrade = self._affordable_upgrade(world)

        if build is None and upgrade is None:
            return None
        if upgrade is None or (
            build is not None
            and (len(world.towers) < MINIMUM_BOARD or build[1] <= upgrade[1])
        ):
            plot, _cost, tower_id = build
            self._bought += 1
            return command.build(plot, tower_id)

        return command.upgrade(upgrade[0], upgrade[2])

    def _affordable_build(self, world: World) -> tuple[tuple[int, int], int, str] | None:
        """(plot, cost, tower id) for the next thing on the list, if affordable."""
        # One of the next two free plots, not always the first. Enough to give
        # each seed a distinct board without turning the bot into a placement
        # optimiser -- which would measure its cleverness rather than the game.
        free = _free_plots(world, limit=2)
        if not free:
            return None

        wanted = SHOPPING_LIST[self._bought % len(SHOPPING_LIST)]
        tower_type = world.tower_types.get(wanted)
        if tower_type is None or world.gold < tower_type.build_cost + RESERVE:
            return None

        plot = free[self.rng.randrange(len(free))]
        return (plot, tower_type.build_cost, wanted)

    def _affordable_upgrade(
        self, world: World
    ) -> tuple[tuple[int, int], int, str] | None:
        """(plot, cost, track) of the cheapest affordable upgrade on any track.

        Cheapest rather than best, across every tower *and* every track, with
        ties broken on tower id and then on `TRACKS` order: this bot is a floor,
        not an optimiser, and an upgrade order that depended on dict or list
        position would make the balance numbers depend on plot ordering.

        Buying purely by price is also what keeps the three tracks honest. If a
        bot that never once asks "would damage help more than cadence here?"
        can still clear the campaign, the tracks are priced as alternatives
        rather than as one right answer and two traps.
        """
        candidates = []
        for tower in world.towers:
            for index, track in enumerate(TRACKS):
                cost = tower.upgrade_cost(track)
                if cost is None or world.gold < cost + RESERVE:
                    continue
                candidates.append((cost, tower.id, index, tower.tile, track))
        if not candidates:
            return None
        cost, _tower_id, _index, tile, track = min(candidates)
        return (tile, cost, track)

    def _can_afford_anything(self, world: World) -> bool:
        return (
            self._affordable_build(world) is not None
            or self._affordable_upgrade(world) is not None
        )


def _free_plots(world: World, limit: int) -> list[tuple[int, int]]:
    """The first `limit` empty plots in the map's reading order.

    Reading order rather than "nearest the path" or "covers the most route" --
    both would be better play and both would make the bracket a measurement of
    the bot's cleverness rather than of the game's difficulty.
    """
    free = []
    for tile in world.level.plots():
        if tile not in world.towers_by_tile:
            free.append(tile)
            if len(free) >= limit:
                break
    return free


def _first_free_plot(world: World) -> tuple[int, int] | None:
    free = _free_plots(world, limit=1)
    return free[0] if free else None


def play(run, bot: Bot, tick_limit: int = 600_000) -> int:
    """Drive a `Run` to its conclusion with `bot`. Returns ticks taken.

    The limit is a stuck-detector, not a time-out to be tuned: a run that has
    not finished in this many ticks has a bug in it -- a wave that never clears,
    a creep that stopped moving -- and silently returning would hide it.

    It is nonetheless calibrated to the length of the campaign, and has to be:
    twenty stages of ten-odd waves is comfortably over three hundred thousand
    ticks played patiently, and a limit set for a four-map campaign reports a
    perfectly healthy run as a bug.
    """
    for _ in range(tick_limit):
        if run.is_over:
            return run.total_ticks
        run.step(bot.decide(run.world))
    raise AssertionError(
        f"the run did not finish in {tick_limit} ticks "
        f"(map {run.map_number}, wave {run.world.wave_number}, "
        f"{len(run.world.creeps)} creeps on the board)"
    )
