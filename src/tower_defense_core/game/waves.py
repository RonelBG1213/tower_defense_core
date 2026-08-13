"""Turning a wave recipe into creeps arriving over time.

`core.level.Wave` is the recipe -- "six grunts 22 ticks apart, then two brutes
after a 120-tick gap". `Schedule` is the live counter that plays it out.

**The whole timetable is computed up front**, at the tick the wave starts,
rather than decided as it goes. Three reasons, and the first is the one that
matters:

* a wave is then a pure function of its data, so the same wave takes the same
  number of ticks every time and a balance number measured once stays true;
* `total_ticks` is known before the first creep spawns, which is what lets the
  HUD show a wave's progress and the early-call bonus know how early "early" is;
* the spawn phase becomes a comparison against a sorted list, with no arithmetic
  in the tick loop at all.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..core.level import Wave


@dataclass
class Schedule:
    """One wave, playing out. Mutated in place by the sim's spawn phase."""

    wave: Wave
    #: (tick, creep_id) pairs in ascending tick order, computed once by
    #: `for_wave`. Never mutated -- `_next` walks it instead, so the timetable
    #: stays inspectable for the whole wave.
    timetable: tuple[tuple[int, str], ...] = ()
    #: Ticks since this wave started.
    ticks: int = 0
    #: How far down the timetable the spawn phase has got.
    _next: int = 0

    @classmethod
    def for_wave(cls, wave: Wave) -> "Schedule":
        timetable: list[tuple[int, str]] = []
        cursor = 0
        for group in wave.groups:
            # `lead_in` is measured from where the previous group left off, so a
            # non-zero one puts brutes *behind* grunts rather than among them.
            cursor += group.lead_in
            for _ in range(group.count):
                timetable.append((cursor, group.creep_id))
                cursor += group.spacing
        return cls(wave=wave, timetable=tuple(timetable))

    @property
    def total_spawns(self) -> int:
        return len(self.timetable)

    @property
    def last_spawn_tick(self) -> int:
        return self.timetable[-1][0] if self.timetable else 0

    @property
    def all_released(self) -> bool:
        """Every creep in this wave is on the board (or already dead).

        Not the same as the wave being *over* -- that also needs the board to be
        empty, which is a question about the world and lives in `World`.
        """
        return self._next >= len(self.timetable)

    def advance(self) -> list[str]:
        """One tick on. Returns the creep type ids to spawn right now.

        A list rather than one id: two groups can legitimately land on the same
        tick, and silently dropping the second would make a wave quietly smaller
        than its data says.
        """
        due: list[str] = []
        while self._next < len(self.timetable) and self.timetable[self._next][0] <= self.ticks:
            due.append(self.timetable[self._next][1])
            self._next += 1
        self.ticks += 1
        return due

    def progress(self) -> float:
        """0 at the start, 1 once the last creep has been released."""
        if self.last_spawn_tick <= 0:
            return 1.0
        return max(0.0, min(1.0, self.ticks / self.last_spawn_tick))
