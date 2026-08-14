"""Small builders shared by the game-layer tests.

Everything here makes a world out of *test* content rather than the shipped
`data/*.json`, so a rebalance cannot break a test that was never about balance.
The tests that deliberately do use the shipped data say so.
"""

from __future__ import annotations

from tower_defense_core.core.level import Level, Wave, WaveSpec
from tower_defense_core.game.command import Command, NOTHING
from tower_defense_core.game.creeps import CreepType
from tower_defense_core.game.sim import step
from tower_defense_core.game.towers import Stats, TowerType, Upgrade
from tower_defense_core.game.world import World

#: A straight corridor with three plots above it. 12 tiles of path, so the route
#: is 176px long and a 0.5-speed creep crosses it in 352 ticks.
STRAIGHT_ROWS = (
    "##############",
    "#..T..T..T...#",
    "S,,,,,,,,,,,,X",
    "#............#",
)

CREEPS = {
    "grunt": CreepType(id="grunt", name="Grunt", sprite="grunt", hp=30, speed=0.5, bounty=3),
    "runner": CreepType(
        id="runner", name="Runner", sprite="runner", hp=10, speed=1.5, bounty=2
    ),
    "brute": CreepType(
        id="brute", name="Brute", sprite="brute", hp=100, speed=0.25, armour=5, bounty=9
    ),
    "warded": CreepType(
        id="warded",
        name="Warded",
        sprite="warded",
        hp=40,
        speed=0.5,
        slow_immune=True,
    ),
    "boss": CreepType(
        id="boss",
        name="Boss",
        sprite="warlord",
        hp=400,
        speed=0.2,
        armour=4,
        bounty=50,
        leak_cost=5,
        shield_period=100,
        shield_ticks=60,
        shield_reduction=0.5,
    ),
}

def rung(cost: int, **changes) -> Upgrade:
    """One upgrade level, written the way `data/towers.json` writes them."""
    return Upgrade(cost=cost, changes=tuple(changes.items()))


TOWERS = {
    # Plain single-target, three tracks, no side effects. The only test tower
    # that sells every track, so the economy tests have one thing to ask about.
    "arrow": TowerType(
        id="arrow",
        name="Arrow",
        sprite="arrow",
        targeting="first",
        cost=10,
        base=Stats(damage=5, range=60, cooldown=20, projectile_speed=6.0),
        tracks={
            "damage": (rung(15, damage=9, range=66), rung(25, damage=14, range=70)),
            "speed": (rung(12, cooldown=16),),
            "spread": (rung(30, shots=2),),
        },
    ),
    # Hitscan, so a test can assert on damage without waiting out flight time.
    "beam": TowerType(
        id="beam",
        name="Beam",
        sprite="laser",
        targeting="strongest",
        cost=20,
        base=Stats(damage=20, range=80, cooldown=30, pierce=10),
    ),
    "splash": TowerType(
        id="splash",
        name="Splash",
        sprite="cannon",
        targeting="first",
        cost=25,
        base=Stats(
            damage=12, range=70, cooldown=40, splash=24, projectile_speed=4.0
        ),
    ),
    "ice": TowerType(
        id="ice",
        name="Ice",
        sprite="ice",
        targeting="first",
        cost=12,
        base=Stats(
            damage=1,
            range=60,
            cooldown=30,
            slow_factor=0.5,
            slow_ticks=60,
            projectile_speed=5.0,
        ),
    ),
    # Hitscan on purpose: a poison test wants the wound to start on a known
    # tick, not whenever a shell happens to arrive.
    "venom": TowerType(
        id="venom",
        name="Venom",
        sprite="poison",
        targeting="first",
        cost=18,
        base=Stats(
            damage=2,
            range=70,
            cooldown=60,
            poison_damage=5,
            poison_ticks=120,
            poison_interval=20,
        ),
    ),
    # Two bullets at two different creeps, hitscan for the same reason.
    "twin": TowerType(
        id="twin",
        name="Twin",
        sprite="arrow",
        targeting="first",
        cost=22,
        base=Stats(damage=6, range=80, cooldown=30, shots=2),
    ),
    # Four shots, four different forms. Hitscan so each lands on the tick it
    # is fired and a test can read the cycle off consecutive ticks.
    "wild": TowerType(
        id="wild",
        name="Wild",
        sprite="chaos",
        targeting="first",
        cost=30,
        base=Stats(damage=8, range=80, cooldown=10),
        cycle=(
            Upgrade(0, (("splash", 20.0),)),
            Upgrade(0, (("pierce", 12),)),
            Upgrade(0, (("slow_factor", 0.5), ("slow_ticks", 60))),
            Upgrade(0, (("poison_damage", 4), ("poison_ticks", 120))),
        ),
    ),
}


def make_level(
    rows=STRAIGHT_ROWS,
    waves=None,
    gold: int = 100,
    lives: int = 10,
    name: str = "Test",
) -> Level:
    if waves is None:
        waves = (Wave(groups=(WaveSpec("grunt", count=3, spacing=30),), bounty=10),)
    return Level(
        name=name, rows=rows, waves=waves, starting_gold=gold, starting_lives=lives
    )


def make_world(level: Level | None = None, seed: int = 0, **kwargs) -> World:
    return World(level or make_level(**kwargs), TOWERS, CREEPS, seed=seed)


def run(world: World, ticks: int, command: Command = NOTHING) -> World:
    """Step `ticks` times, issuing `command` only on the first.

    Only the first because a Command is a request the player makes once --
    repeating a BUILD every tick would just produce a refusal per tick and bury
    whatever the test was actually looking at.
    """
    for index in range(ticks):
        step(world, command if index == 0 else NOTHING)
    return world


def run_until(world: World, predicate, limit: int = 20_000) -> int:
    """Step until `predicate(world)` holds. Returns the tick it happened on.

    Raises rather than returning a sentinel on running out: a test that silently
    accepts "it never happened" is a test that passes when the game breaks.
    """
    for _ in range(limit):
        if predicate(world):
            return world.tick
        step(world)
    raise AssertionError(f"predicate never held within {limit} ticks (tick={world.tick})")


def skip_to_wave_start(world: World) -> None:
    """Burn the pre-wave gap so a test can get straight to the fight."""
    run_until(world, lambda w: w.wave_running)
