"""An ordered run of maps, and the rule for what carries between them.

**Lives carry. Gold does not.** That one asymmetry is the whole progression
system, and it is worth stating plainly because everything about how the game
feels follows from it:

* carrying lives makes a campaign a single arc -- a wave you nearly leaked on
  map one is still with you at the boss, so clearing a map badly costs
  something without ending the run;
* resetting gold means every map is a fresh economy, so a fortune banked on an
  easy map cannot trivialise a hard one, and the tower you must build first is
  a real decision on all twenty stages rather than only the first.

Between maps the player is refunded a fixed number of lives (`heal_per_map`),
which is the dial deciding whether the carry-over is tense or punishing. Too
small and the campaign is unwinnable while every map is fine alone; too large
and the carry-over may as well not exist.
"""

from __future__ import annotations

from dataclasses import dataclass

from .level import Level


@dataclass(frozen=True)
class Campaign:
    maps: tuple[Level, ...]

    #: Lives handed back for clearing a map. Applied on the way out of a map,
    #: never on the way in, so the last map pays nothing and the number cannot
    #: quietly inflate the score at the end of a run.
    heal_per_map: int = 3

    def __len__(self) -> int:
        return len(self.maps)

    def __getitem__(self, index: int) -> Level:
        return self.maps[index]

    @property
    def starting_lives(self) -> int:
        """Lives a fresh campaign begins with -- the first map's, not a global.

        Keeping it on the map means a single map played standalone (`--map 3`)
        starts with a sensible number rather than with nothing.
        """
        return self.maps[0].starting_lives if self.maps else 0

    def lives_after_clearing(self, index: int, lives: int) -> int:
        """Lives carried into the next map after clearing map `index`.

        Never exceeds where the campaign started -- the heal is a refund, not a
        way to bank more lives than you were ever issued. Without the ceiling, a
        cautious player arrives at the boss with more margin than the game was
        balanced to give.
        """
        if index >= len(self.maps) - 1:
            return lives
        return min(self.starting_lives, lives + self.heal_per_map)

    def problems(self, known_creeps: frozenset[str] | None = None) -> list[str]:
        """Everything that would stop this campaign being finishable.

        Collected across every map so a broken map four is reported before the
        player spends ten minutes reaching it, rather than after.
        """
        if not self.maps:
            return ["the campaign has no maps in it"]

        issues: list[str] = []
        for index, level in enumerate(self.maps, start=1):
            for problem in level.problems(known_creeps):
                issues.append(f"map {index} ({level.name}): {problem}")

        if self.heal_per_map < 0:
            issues.append(f"heal_per_map is {self.heal_per_map}; it cannot be negative")
        return issues

    @property
    def is_playable(self) -> bool:
        return not self.problems()
