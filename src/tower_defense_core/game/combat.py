"""Turning a tower's cooldown reaching zero into a creep losing health.

The damage pipeline is one function, `effective_damage`, and it is deliberately
the only place the three reductions meet:

    raw  ->  minus (armour - pierce)  ->  times shield  ->  floor of 1

**The floor of 1 is the most important number in the game.** It is why armour
changes *which* tower you want rather than only how many: a 4-damage arrow into
armour 7 does 1, so ninety arrows kill a brute and the brute walks. A 22-damage
laser with pierce 10 ignores the armour entirely. Remove the floor and armoured
creeps become invulnerable to whole towers; make it a percentage and every tower
becomes a slightly worse version of every other.

Poison is the one thing that does not go through the armour step at all. That is
not an exemption bolted on; it is what the tower is: a wound rather than an
impact, so plate does nothing about it and a shield -- which is a field over the
whole creep -- still does.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..core.vec2 import Vec2
from .creeps import Creep
from .events import Event, EventKind
from .targeting import acquire_many
from .towers import Stats

if TYPE_CHECKING:  # pragma: no cover - typing only, never imported at runtime
    from .world import Projectile, World


def effective_damage(
    raw: int,
    armour: int,
    pierce: int = 0,
    shielded: bool = False,
    shield_reduction: float = 1.0,
) -> int:
    """What actually gets through. Never less than 1.

    Armour is flat and applies first; a shield is a multiplier and applies to
    what armour left. That order matters: the other way round, the boss's shield
    would be worth less against exactly the piercing shots it exists to blunt.
    """
    after_armour = raw - max(0, armour - pierce)
    if shielded:
        after_armour = int(after_armour * shield_reduction)
    return max(1, after_armour)


def damage_creep(
    world: "World",
    creep: Creep,
    raw: int,
    source_id: int,
    pierce: int = 0,
    ignore_armour: bool = False,
) -> int:
    """Apply one hit. Returns what landed.

    Pays the bounty and emits the kill here rather than in a later sweep, so a
    splash that kills three creeps pays for three of them on the tick it landed
    and the player's gold never lags a frame behind what they watched happen.

    `pierce` is a number rather than the shot it came from, so a dose of poison
    and a cannon shell reach this by the same door.
    """
    if not creep.is_alive:
        return 0

    dealt = effective_damage(
        raw,
        armour=0 if ignore_armour else creep.type.armour,
        pierce=pierce,
        shielded=creep.is_shielded,
        shield_reduction=creep.type.shield_reduction,
    )
    creep.hp -= dealt
    creep.flash = 6  # cosmetic; the sim never reads it back
    creep.last_hit_by = source_id

    world.emit(
        Event(EventKind.HIT, creep.world_pos, source_id=creep.id, amount=dealt)
    )

    if not creep.is_alive:
        world.gold += creep.type.bounty
        world.emit(
            Event(
                EventKind.KILL,
                creep.world_pos,
                source_id=creep.id,
                amount=creep.type.bounty,
            )
        )
    return dealt


def apply_shot(
    world: "World",
    stats: Stats,
    impact: Vec2,
    direct: Creep | None,
    source_id: int,
) -> None:
    """Land one shot at `impact`, on `direct` and on whatever splash catches.

    `direct` may be None -- a homing shell whose target died in flight still
    detonates where it was going, which is the difference between a cannon that
    feels like artillery and one that feels like it cheats. A single-target shot
    in the same situation simply fizzles, and that is the cost of its precision.
    """
    hit_ids: set[int] = set()

    if direct is not None and direct.is_alive:
        damage_creep(world, direct, stats.damage, source_id, pierce=stats.pierce)
        _apply_riders(direct, stats, source_id)
        hit_ids.add(direct.id)

    if stats.splash > 0.0:
        # Full damage inside the radius, none outside. Falloff would be more
        # realistic and would make a cannon impossible to place deliberately.
        for creep in world.creeps_near(impact, stats.splash):
            if creep.id in hit_ids or not creep.is_alive:
                continue
            if impact.distance_to(creep.world_pos) > stats.splash + creep.radius:
                continue
            damage_creep(world, creep, stats.damage, source_id, pierce=stats.pierce)
            _apply_riders(creep, stats, source_id)
            hit_ids.add(creep.id)

    if not hit_ids:
        world.emit(Event(EventKind.SHOT_SPENT, impact, source_id=source_id))


def _apply_riders(creep: Creep, stats: Stats, source_id: int) -> None:
    """The things a shot leaves behind on what it hit: a slow, a wound."""
    if stats.slows:
        creep.apply_slow(stats.slow_factor, stats.slow_ticks)
    if stats.poisons:
        creep.apply_poison(
            stats.poison_damage, stats.poison_ticks, stats.poison_interval, source_id
        )


# --- the three phases the sim calls ------------------------------------------
def tick_poison(world: "World") -> None:
    """Let every wound bite that is due to.

    Called from the sim's *timers* phase, before anything moves. That ordering
    is the whole reason poison is a real answer to a brute rather than a
    consolation prize: a creep the poison finishes this tick dies on the step
    before the leak check, so a dose landed a second ago can still stop
    something on the goal tile.
    """
    for creep in world.creeps:
        if not creep.is_alive or not creep.is_poisoned:
            continue

        creep.poison_ticks -= 1
        creep.poison_next -= 1
        if creep.poison_next <= 0:
            creep.poison_next = creep.poison_interval
            damage_creep(
                world,
                creep,
                creep.poison_damage,
                creep.poison_source if creep.poison_source is not None else -1,
                ignore_armour=True,
            )

        if creep.poison_ticks <= 0:
            creep.clear_poison()


def fire_towers(world: "World") -> None:
    """Every tower off cooldown picks its targets and shoots.

    **In tower-id order.** Two towers resolving in a different order can kill
    different creeps -- the first one to fire may finish a creep the second
    would otherwise have wasted a shot on -- so the order has to be a decision
    rather than whatever the list happened to hold, or a seeded map stops
    replaying.

    A tower with `shots` above one sends one bullet at each of that many
    *different* creeps, ranked by its own targeting policy. When fewer are in
    range than it has bullets the spare ones double up on the best target, so
    spread is never a downgrade against a single brute -- it is coverage against
    a wave and raw damage against one thing.
    """
    for tower in sorted(world.towers, key=lambda t: t.id):
        if tower.cooldown > 0:
            continue

        wanted = tower.shots
        targets = acquire_many(tower, world.creeps_near(tower.pos, tower.range), wanted)
        if not targets:
            continue

        tower.cooldown = tower.stats.cooldown
        tower.facing = (targets[0].world_pos - tower.pos).angle()
        tower.muzzle_flash = 4
        world.emit(
            Event(
                EventKind.SHOOT,
                tower.pos,
                source_id=tower.id,
                amount=tower.stats.damage,
            )
        )

        for index in range(wanted):
            # Doubling up on the best target rather than skipping the bullet.
            target = targets[index] if index < len(targets) else targets[0]
            stats = tower.stats_for_shot(index)
            if stats.is_hitscan:
                # A beam. It lands this tick, on the creep that was picked,
                # wherever that creep now is -- there is no flight for it to be
                # dodged during.
                apply_shot(world, stats, target.world_pos, target, tower.id)
            else:
                world.launch(tower, target, stats)

        # After the volley, so every bullet in it read a consecutive slice of a
        # chaos tower's cycle rather than all reading the same mode.
        tower.shots_fired += wanted


def resolve_projectiles(world: "World") -> None:
    """Fly, home, land, expire.

    Shots home on their target's *current* position rather than on where it was
    when they were fired. Without homing, an ice-slowed creep would make every
    shell a guaranteed hit and an unslowed runner would make every shell a
    guaranteed miss, so flight speed would stop meaning anything.
    """
    survivors: list["Projectile"] = []

    for shot in world.projectiles:
        shot.ticks_left -= 1
        if shot.ticks_left <= 0:
            world.emit(Event(EventKind.SHOT_SPENT, shot.pos, source_id=shot.owner_id))
            continue

        target = world.creep_by_id(shot.target_id)
        if target is not None and target.is_alive:
            shot.aim = target.world_pos
        else:
            # Target gone. Keep the last aim point and commit to it -- see
            # apply_shot for why a shell still detonates and a bolt does not.
            target = None

        to_aim = shot.aim - shot.pos
        reach = target.radius if target is not None else 1.0
        if to_aim.length() <= shot.speed + reach:
            apply_shot(world, shot.stats, shot.aim, target, shot.owner_id)
            continue

        shot.pos = shot.pos + to_aim.normalized() * shot.speed
        survivors.append(shot)

    world.projectiles = survivors
