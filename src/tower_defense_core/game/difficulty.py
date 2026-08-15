"""Easy, Normal and Hard, as a transform rather than as three campaigns.

There is **one** `campaign.json` and **one** `creeps.json`. A difficulty is a
pure function over the pair of them, applied once before a `Run` is built:

    campaign, creeps = difficulty.apply(campaign, creeps)
    run = Run(campaign, towers, creeps)

Everything downstream of that line -- `World`, `sim`, the three bots, every
tower and every rule -- learns nothing. There is no difficulty flag in the tick
loop and no branch anywhere that asks which one is being played. That is the
whole design, and it buys three things worth having:

* the twenty stages stay one authored artifact, so a stage tuned in
  `tools/make_level.py` is tuned on every difficulty at once rather than in
  three files that drift;
* a difficulty is testable without simulating anything, because it is
  arithmetic on frozen content;
* **Normal is the identity.** Every multiplier is 1.0 and the lives and heal
  match what the generator writes, so playing on Normal is bit-for-bit the game
  that ships and every balance number measured for it stays true. That is
  asserted in `tests/test_difficulty.py`, not assumed -- if someone edits
  `STARTING_LIVES` in the generator without editing `data/difficulty.json`, the
  test says the two have drifted.

What each one moves, and what it deliberately does not, is written down in
`data/difficulty.json`.

The one thing that has to be re-checked after a transform is the opening purse:
Hard multiplies a stage's gold by 0.9, and a stage that cannot afford a board on
arrival is unwinnable through no fault of the player. `problems()` runs
`economy.opening_purse_problems` -- the same rule the generator runs -- over
every stage, and `main.py` refuses to start on it exactly as it refuses to start
on a broken campaign.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, replace
from pathlib import Path

from ..core.campaign import Campaign
from ..core.level import Level, Wave
from . import economy
from .creeps import CreepType
from .towers import TowerType

#: Played when nothing says otherwise. The identity difficulty -- see the module
#: docstring for why that matters more than it looks like it should.
DEFAULT_ID = "normal"


@dataclass(frozen=True)
class Difficulty:
    """One tier. Content, like a `TowerType` -- tuning it means editing
    `data/difficulty.json`, never this file."""

    id: str
    name: str
    blurb: str

    #: Absolute, not multipliers. Both so that "Normal is today's game" is an
    #: equality a test can check rather than a rounding coincidence, and because
    #: a life is a countable thing a player reads off the HUD -- "30 lives" is a
    #: promise, "1.5x lives" is arithmetic homework.
    starting_lives: int
    heal_per_map: int

    #: Multipliers, because these apply across twenty stages of different
    #: numbers and an absolute would flatten the curve the stages describe.
    creep_hp: float = 1.0
    creep_count: float = 1.0
    #: Applies to a stage's opening purse *and* to its per-wave bounty. Not to a
    #: creep's kill bounty, which is a statement about what that creep is worth
    #: and is the same creep on every difficulty.
    gold: float = 1.0

    @property
    def is_default(self) -> bool:
        return self.id == DEFAULT_ID

    @property
    def is_easier(self) -> bool:
        """Softer than the game as designed. What the HUD tag colours itself by.

        Measured against the identity rather than against the other tiers,
        because a `Difficulty` does not know what else was loaded -- and because
        the identity is a real fixed point in this design rather than an
        arbitrary one to compare with.
        """
        return self.creep_hp < 1.0 or self.creep_count < 1.0 or self.gold > 1.0

    # --- the transform -------------------------------------------------------
    def apply(
        self, campaign: Campaign, creep_types: dict[str, CreepType]
    ) -> tuple[Campaign, dict[str, CreepType]]:
        """The pair a `Run` should be built from. Nothing is mutated.

        Both halves are needed together and are returned together on purpose: a
        campaign scaled for Hard played against unscaled creeps is a difficulty
        nobody designed, and two separate calls is how that happens.
        """
        return (self._campaign(campaign), self._creeps(creep_types))

    def _creeps(self, creep_types: dict[str, CreepType]) -> dict[str, CreepType]:
        return {
            key: replace(creep, hp=_scaled(creep.hp, self.creep_hp))
            for key, creep in creep_types.items()
        }

    def _campaign(self, campaign: Campaign) -> Campaign:
        return Campaign(
            maps=tuple(self._level(level) for level in campaign.maps),
            heal_per_map=self.heal_per_map,
        )

    def _level(self, level: Level) -> Level:
        return replace(
            level,
            waves=tuple(self._wave(wave) for wave in level.waves),
            starting_gold=_scaled(level.starting_gold, self.gold),
            starting_lives=self.starting_lives,
        )

    def _wave(self, wave: Wave) -> Wave:
        return Wave(
            groups=tuple(
                group._replace(count=_scaled(group.count, self.creep_count))
                for group in wave.groups
            ),
            # Floored at zero rather than at one: a wave with no completion
            # bounty is a legitimate thing to write, unlike a wave with no
            # creeps in it.
            bounty=max(0, round(wave.bounty * self.gold)),
        )

    # --- validation ----------------------------------------------------------
    def problems(
        self, campaign: Campaign, tower_types: dict[str, TowerType]
    ) -> list[str]:
        """Everything that would stop this difficulty being finishable.

        Takes the *untransformed* campaign and transforms it itself, so a caller
        cannot check one thing and then play another.

        The purse rule is the check that earns this method's existence. Every
        stage passed it when it was written, but Hard multiplies the purse by
        0.9 and stage one clears the floor by twelve gold -- one edit away from a
        campaign that is unwinnable on arrival at every stage, for a reason that
        would read as the stages being too hard.
        """
        scaled = self._campaign(campaign)
        # Creep ids are not checked here -- the transform never renames a creep,
        # so a campaign naming one that does not exist is a content bug that
        # main.py has already refused on before this is reached.
        issues = [f"{self.name}: {problem}" for problem in scaled.problems()]
        for index, level in enumerate(scaled.maps, start=1):
            for problem in economy.opening_purse_problems(level, tower_types):
                issues.append(f"{self.name}: stage {index} ({level.name}) {problem}")
        return issues


def _scaled(value: int, factor: float) -> int:
    """A whole number scaled, never down to nothing.

    The floor is the point. A creep count rounding to zero makes
    `Level.problems()` report "wave sends 0 grunt" -- a complaint about the
    content, from a difficulty, about a stage that is fine.
    """
    return max(1, round(value * factor))


def load_difficulties(path: Path) -> dict[str, Difficulty]:
    """Read `data/difficulty.json`, in file order.

    File order is menu order and is meant to be read as easiest-first; a test
    checks that the lives actually descend along it, so the order cannot quietly
    stop meaning anything. Keys starting with an underscore are comments, as in
    every other content file here.
    """
    payload = json.loads(path.read_text(encoding="utf-8"))
    return {
        key: Difficulty(
            id=key,
            name=value.get("name", key.title()),
            blurb=value.get("blurb", ""),
            starting_lives=int(value["starting_lives"]),
            heal_per_map=int(value["heal_per_map"]),
            creep_hp=float(value.get("creep_hp", 1.0)),
            creep_count=float(value.get("creep_count", 1.0)),
            gold=float(value.get("gold", 1.0)),
        )
        for key, value in payload.items()
        if not key.startswith("_")
    }


def pick(difficulties: dict[str, Difficulty], wanted: str = "") -> Difficulty:
    """The named difficulty, or the default, or the first one there is.

    The last fallback is not defensive padding -- it is what keeps a stripped
    `difficulty.json` (one tier, for a demo build) from being a crash instead of
    a one-difficulty game.
    """
    if not difficulties:
        # Reachable only from a hand-edited content file, which is exactly when
        # a StopIteration from three frames down is the least useful thing to say.
        raise ValueError("difficulty.json defines no difficulties")
    if wanted and wanted in difficulties:
        return difficulties[wanted]
    if DEFAULT_ID in difficulties:
        return difficulties[DEFAULT_ID]
    return next(iter(difficulties.values()))
