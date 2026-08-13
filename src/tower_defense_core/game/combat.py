"""Turning a tower's cooldown reaching zero into a creep losing health.

The damage pipeline is one function, `effective_damage`, and it is deliberately
the only place the three reductions meet:

    raw  ->  minus (armour - pierce)  ->  times shield  ->  floor of 1

**The floor of 1 is the most important number in the game.** It is why armour
changes *which* tower you want rather than only how many: a 4-damage arrow into
armour 4 does 1, so ninety arrows kill a brute and the brute walks. A 22-damage
tesla with pierce 10 ignores the armour entirely. Remove the floor and armoured
creeps become invulnerable to whole towers; make it a percentage and every tower
becomes a slightly worse version of every other.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..core.vec2 import Vec2
from .creeps import Creep
from .events import Event, EventKind
from .targeting import acquire
from .towers import Tier, Tower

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


def damage_creep(world: "World", creep: Creep, raw: int, tier: Tier, source_id: int) -> int:
    """Apply one hit. Returns what landed.

    Pays the bounty and emits the kill here rather than in a later sweep, so a
    splash that kills three creeps pays for three of them on the tick it landed
    and the player's gold never lags a frame behind what they watched happen.
    """
    if not creep.is_alive:
        return 0

    dealt = effective_damage(
        raw,
        armour=creep.type.armour,
        pierce=tier.pierce,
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
    tier: Tier,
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
        damage_creep(world, direct, tier.damage, tier, source_id)
        _maybe_slow(direct, tier)
        hit_ids.add(direct.id)

    if tier.splash > 0.0:
        # Full damage inside the radius, none outside. Falloff would be more
        # realistic and would make a cannon impossible to place deliberately.
        for creep in world.creeps_near(impact, tier.splash):
            if creep.id in hit_ids or not creep.is_alive:
                continue
            if impact.distance_to(creep.world_pos) > tier.splash + creep.radius:
                continue
            damage_creep(world, creep, tier.damage, tier, source_id)
            _maybe_slow(creep, tier)
            hit_ids.add(creep.id)

    if not hit_ids:
        world.emit(Event(EventKind.SHOT_SPENT, impact, source_id=source_id))


def _maybe_slow(creep: Creep, tier: Tier) -> None:
    if tier.slows:
        creep.apply_slow(tier.slow_factor, tier.slow_ticks)


# --- the two phases the sim calls --------------------------------------------
def fire_towers(world: "World") -> None:
    """Every tower off cooldown picks a target and shoots.

    **In tower-id order.** Two towers resolving in a different order can kill
    different creeps -- the first one to fire may finish a creep the second
    would otherwise have wasted a shot on -- so the order has to be a decision
    rather than whatever the list happened to hold, or a seeded map stops
    replaying.
    """
    for tower in sorted(world.towers, key=lambda t: t.id):
        if tower.cooldown > 0:
            continue

        target = acquire(tower, world.creeps_near(tower.pos, tower.range))
        if target is None:
            continue

        tier = tower.tier
        tower.cooldown = tier.cooldown
        tower.facing = (target.world_pos - tower.pos).angle()
        tower.muzzle_flash = 4
        world.emit(
            Event(EventKind.SHOOT, tower.pos, source_id=tower.id, amount=tier.damage)
        )

        if tier.is_hitscan:
            # A beam. It lands this tick, on the creep that was picked, wherever
            # that creep now is -- there is no flight for it to be dodged during.
            apply_shot(world, tier, target.world_pos, target, tower.id)
        else:
            world.launch(tower, target)


def resolve_projectiles(world: "World") -> None:
    """Fly, home, land, expire.

    Shots home on their target's *current* position rather than on where it was
    when they were fired. Without homing, a frost-slowed creep would make every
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
            apply_shot(world, shot.tier, shot.aim, target, shot.owner_id)
            continue

        shot.pos = shot.pos + to_aim.normalized() * shot.speed
        survivors.append(shot)

    world.projectiles = survivors
