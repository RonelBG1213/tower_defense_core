"""Which creep a tower shoots at.

This is the tower defense analogue of an enemy brain: a short, named policy,
chosen per tower by data, with the code living here. Four of them, each about
five lines, and the whole interest of the game's placement layer comes from the
fact that they disagree.

**Every policy breaks ties on creep id.** That is not decoration. Two creeps
spawned on the same tick sit at exactly the same `distance` forever, so `first`
and `last` are genuinely tied for the whole wave -- and a policy that resolved
that by list order would reshuffle whenever the creep list was rebuilt, which is
how a seeded run stops replaying.
"""

from __future__ import annotations

from typing import Callable, Iterable

from ..core.vec2 import Vec2
from .creeps import Creep
from .towers import Tower


class UnknownPolicy(KeyError):
    """A tower asked for a target policy that does not exist."""


def _first(creep: Creep, origin: Vec2) -> tuple:
    """Nearest the goal. The default, and usually the right one: a creep you let
    past is a creep every tower behind you also has to deal with."""
    return (-creep.distance, creep.id)


def _last(creep: Creep, origin: Vec2) -> tuple:
    """Furthest from the goal. Wrong for holding a line, right for a tower whose
    job is to soften a wave before it reaches the towers that kill it."""
    return (creep.distance, creep.id)


def _closest(creep: Creep, origin: Vec2) -> tuple:
    """Nearest the tower. Maximises hits landed, ignores whether they matter."""
    return (origin.distance_sq_to(creep.world_pos), creep.id)


def _strongest(creep: Creep, origin: Vec2) -> tuple:
    """Most health remaining. What a cannon or a laser wants -- an expensive slow
    shot spent on a swarm creep that a passing arrow would have killed is the
    single most common way to waste a laser."""
    return (-creep.hp, -creep.distance, creep.id)


#: The sort key each policy ranks candidates by. Lowest wins, which is why the
#: "more is better" keys are negated.
POLICIES: dict[str, Callable[[Creep, Vec2], tuple]] = {
    "first": _first,
    "last": _last,
    "closest": _closest,
    "strongest": _strongest,
}

#: The order the UI cycles through them in. A tuple rather than `POLICIES.keys()`
#: so the cycle order is a decision rather than an artifact of dict insertion.
POLICY_ORDER = ("first", "last", "closest", "strongest")


def next_policy(name: str) -> str:
    """The next policy in the cycle. What clicking a tower's policy button does."""
    try:
        index = POLICY_ORDER.index(name)
    except ValueError:
        return POLICY_ORDER[0]
    return POLICY_ORDER[(index + 1) % len(POLICY_ORDER)]


def acquire_many(tower: Tower, candidates: Iterable[Creep], count: int) -> list[Creep]:
    """The best `count` creeps this tower could shoot, best first.

    `candidates` is a broadphase result -- possibly containing creeps out of
    range, possibly containing dead ones -- so both are filtered here rather
    than trusted from the caller.

    Range is tested against `creep.world_pos`, which the sim's move phase
    stamped on this tick. Reading it here rather than calling `route.point_at`
    is what keeps the cost one lookup per creep instead of one per tower per
    creep -- and it is why targeting must run after movement, never before.

    A spread tower asks for several and gets *distinct* creeps, ranked by the
    same policy that would have chosen its single target. Ranking them rather
    than picking a second one at random is what makes spread readable: the
    bullets go to the creeps you would have shot next anyway.
    """
    policy = POLICIES.get(tower.target_policy)
    if policy is None:
        known = ", ".join(sorted(POLICIES))
        raise UnknownPolicy(
            f"tower '{tower.type.id}' wants targeting '{tower.target_policy}', "
            f"which does not exist; known policies: {known}"
        )

    in_range = [
        creep
        for creep in candidates
        if creep.is_alive and tower.in_range(creep.world_pos)
    ]
    if not in_range or count <= 0:
        return []
    if count == 1:
        # The overwhelmingly common case, and a full sort of everything in
        # range for it would be the most expensive thing in the tick loop.
        return [min(in_range, key=lambda creep: policy(creep, tower.pos))]
    in_range.sort(key=lambda creep: policy(creep, tower.pos))
    return in_range[:count]


def acquire(tower: Tower, candidates: Iterable[Creep]) -> Creep | None:
    """The one creep this tower should shoot, or None if nothing is in range."""
    best = acquire_many(tower, candidates, 1)
    return best[0] if best else None
