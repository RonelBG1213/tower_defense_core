"""Tower content, the three upgrade tracks, and the cost arithmetic the economy
depends on.

Three rules from `game/towers.py` are defended here rather than trusted, because
every one of them fails silently: a track that writes another track's field, an
upgrade that is worse than the level below it, and a chaos mode that overwrites
the very stat its damage track sells.
"""

from __future__ import annotations

import pytest

from tower_defense_core import config
from tower_defense_core.core.vec2 import Vec2
from tower_defense_core.game.towers import (
    SELL_REFUND,
    TRACKS,
    Stats,
    TowerType,
    Upgrade,
    build,
    load_towers,
)


def rung(cost: int, **changes) -> Upgrade:
    return Upgrade(cost=cost, changes=tuple(changes.items()))


def make_type(cost: int = 10) -> TowerType:
    return TowerType(
        id="t",
        name="T",
        sprite="arrow",
        cost=cost,
        base=Stats(damage=5, range=50, cooldown=30),
        tracks={
            "damage": (rung(20, damage=9), rung(40, damage=15)),
            "speed": (rung(15, cooldown=24),),
        },
    )


# --- the shipped roster ------------------------------------------------------
def test_loads_the_shipped_content() -> None:
    towers = load_towers(config.TOWERS_DATA)
    assert {"arrow", "cannon", "ice", "poison", "laser", "chaos"} == set(towers)


def test_underscore_keys_are_comments_not_towers() -> None:
    assert not any(key.startswith("_") for key in load_towers(config.TOWERS_DATA))


def test_every_shipped_tower_has_sprites_the_atlas_knows() -> None:
    for tower in load_towers(config.TOWERS_DATA).values():
        assert tower.sprite in config.SPRITE_ORDER, tower.id
        assert tower.base.projectile_sprite in config.SPRITE_ORDER, tower.id


def test_every_shipped_tower_sells_damage_and_speed() -> None:
    # Spread is optional -- the laser sells one level of it and that is a
    # design decision -- but a tower you cannot make hit harder or faster is a
    # tower with nothing to spend gold on.
    for tower in load_towers(config.TOWERS_DATA).values():
        assert tower.levels_on("damage") >= 1, tower.id
        assert tower.levels_on("speed") >= 1, tower.id


def test_tracks_never_write_each_others_fields() -> None:
    """The rule that makes application order irrelevant.

    If `speed` also set damage, then which track was applied last would decide
    what a tower does, and two towers with the same levels bought in a
    different order would be different weapons.
    """
    for tower in load_towers(config.TOWERS_DATA).values():
        seen: dict[str, str] = {}
        for track in TRACKS:
            for level in tower.tracks.get(track, ()):
                for name in level.fields:
                    assert seen.setdefault(name, track) == track, (
                        f"{tower.id}: both '{seen[name]}' and '{track}' write "
                        f"'{name}'"
                    )


def test_a_chaos_mode_never_overwrites_a_track() -> None:
    """A cycle is applied *over* the resolved stats, so a mode that wrote
    `damage` would silently cancel every damage level the player had bought."""
    for tower in load_towers(config.TOWERS_DATA).values():
        owned = {
            name
            for track in TRACKS
            for level in tower.tracks.get(track, ())
            for name in level.fields
        }
        for mode in tower.cycle:
            assert not (mode.fields & owned), tower.id


def test_upgrades_never_get_worse() -> None:
    """Each level is a table rather than a multiplier, so nothing enforces this
    arithmetically -- it has to be checked against the data."""
    for tower in load_towers(config.TOWERS_DATA).values():
        for track in TRACKS:
            levels = tower.tracks.get(track, ())
            steps = [tower.stats_for({track: n}) for n in range(len(levels) + 1)]
            for lower, higher in zip(steps, steps[1:]):
                assert higher.damage >= lower.damage, (tower.id, track)
                assert higher.range >= lower.range, (tower.id, track)
                assert higher.cooldown <= lower.cooldown, (tower.id, track)
                assert higher.shots >= lower.shots, (tower.id, track)
                assert higher.splash >= lower.splash, (tower.id, track)
                assert higher.pierce >= lower.pierce, (tower.id, track)
                assert higher.slow_factor <= lower.slow_factor, (tower.id, track)
                assert higher.poison_damage >= lower.poison_damage, (tower.id, track)
            for cheaper, dearer in zip(levels, levels[1:]):
                assert dearer.cost > cheaper.cost, (tower.id, track)


# --- who does what -----------------------------------------------------------
# The identity table. Each of these is a tower's whole reason to exist, and each
# would be a silent balance change if it leaked onto a second tower.
def shipped_stats(tower, levels=None):
    """Base and fully-upgraded, plus every chaos mode."""
    tower_levels = levels or {track: tower.levels_on(track) for track in TRACKS}
    resolved = [tower.base, tower.stats_for(tower_levels)]
    return resolved + [mode.applied_to(resolved[-1]) for mode in tower.cycle]


@pytest.mark.parametrize(
    "trait, owners",
    [
        ("is_hitscan", {"laser"}),
        ("pierces", {"laser", "chaos"}),
        ("slows", {"ice", "chaos"}),
        ("poisons", {"poison", "chaos"}),
        ("splashes", {"cannon", "chaos"}),
    ],
)
def test_only_the_right_towers_have_each_trait(trait: str, owners: set[str]) -> None:
    checks = {
        "is_hitscan": lambda s: s.is_hitscan,
        "pierces": lambda s: s.pierce > 0,
        "slows": lambda s: s.slows,
        "poisons": lambda s: s.poisons,
        "splashes": lambda s: s.splash > 0,
    }
    has = checks[trait]
    for tower_id, tower in load_towers(config.TOWERS_DATA).items():
        found = any(has(stats) for stats in shipped_stats(tower))
        assert found == (tower_id in owners), tower_id


def test_the_chaos_tower_is_four_different_shots() -> None:
    chaos = load_towers(config.TOWERS_DATA)["chaos"]
    assert len(chaos.cycle) == 4
    forms = {mode.fields for mode in chaos.cycle}
    assert len(forms) == 4, "two chaos modes do the same thing"


# --- costs -------------------------------------------------------------------
def test_build_cost_is_the_cost() -> None:
    assert make_type(cost=10).build_cost == 10


def test_upgrade_cost_is_the_next_rung_and_none_at_the_top() -> None:
    tower_type = make_type()
    assert tower_type.upgrade_cost("damage", 0) == 20
    assert tower_type.upgrade_cost("damage", 1) == 40
    assert tower_type.upgrade_cost("damage", 2) is None
    assert tower_type.upgrade_cost("spread", 0) is None, "sells no spread at all"


def test_invested_is_everything_sunk_in_across_every_track() -> None:
    tower_type = make_type(cost=10)
    assert tower_type.invested({}) == 10
    assert tower_type.invested({"damage": 2}) == 10 + 20 + 40
    assert tower_type.invested({"damage": 1, "speed": 1}) == 10 + 20 + 15


def test_selling_refunds_a_fraction_of_everything_invested() -> None:
    # Below 1 on purpose: if selling were free, the optimal play would be to
    # re-place the whole board every wave.
    tower_type = make_type(cost=10)
    assert tower_type.refund({"damage": 2}) == int(70 * SELL_REFUND)
    assert SELL_REFUND < 1.0


# --- resolving stats ---------------------------------------------------------
def test_levels_lay_over_the_base() -> None:
    tower_type = make_type()
    assert tower_type.stats_for({}).damage == 5
    assert tower_type.stats_for({"damage": 1}).damage == 9
    assert tower_type.stats_for({"damage": 2, "speed": 1}).cooldown == 24
    assert tower_type.stats_for({"damage": 2, "speed": 1}).damage == 15


def test_a_level_beyond_the_top_is_ignored_rather_than_crashing() -> None:
    # Nothing should ever produce one, but a slice is cheaper than a guard at
    # every call site and this pins the behaviour either way.
    assert make_type().stats_for({"damage": 9}).damage == 15


# --- live state --------------------------------------------------------------
def test_a_new_tower_starts_on_cooldown() -> None:
    # Otherwise dropping a tower on top of a creep deletes it the same tick the
    # gold leaves your hand, which is a spell rather than a defense.
    tower_type = make_type()
    tower = build(1, tower_type, (3, 4), Vec2(56, 72))
    assert tower.cooldown == tower_type.base.cooldown


def test_a_tower_reads_its_current_levels() -> None:
    tower = build(1, make_type(), (0, 0), Vec2(0, 0))
    assert tower.stats.damage == 5
    tower.levels["damage"] = 2
    tower.refresh()
    assert tower.stats.damage == 15
    assert not tower.can_upgrade("damage")
    assert tower.upgrade_cost("damage") is None
    assert tower.total_level == 2


def test_range_test_uses_the_current_stats() -> None:
    tower_type = TowerType(
        id="t",
        name="T",
        sprite="arrow",
        cost=10,
        base=Stats(damage=1, range=20, cooldown=10),
        tracks={"damage": (rung(10, range=60),)},
    )
    tower = build(1, tower_type, (0, 0), Vec2(0, 0))
    assert not tower.in_range(Vec2(40, 0))
    tower.levels["damage"] = 1
    tower.refresh()
    assert tower.in_range(Vec2(40, 0))


def test_the_cheapest_upgrade_breaks_ties_on_track_order() -> None:
    """What clicking a tower buys. Predictable rather than whichever the dict
    happened to yield first, or clicking twice is a lottery."""
    tower_type = TowerType(
        id="t",
        name="T",
        sprite="arrow",
        cost=10,
        base=Stats(damage=1, range=20, cooldown=10),
        tracks={"damage": (rung(20, damage=2),), "speed": (rung(20, cooldown=8),)},
    )
    tower = build(1, tower_type, (0, 0), Vec2(0, 0))
    assert tower.cheapest_upgrade() == "damage"
    tower.levels["damage"] = 1
    assert tower.cheapest_upgrade() == "speed"
    tower.levels["speed"] = 1
    assert tower.cheapest_upgrade() is None
    assert not tower.has_any_upgrade


def test_a_cycle_rotates_per_bullet_and_per_volley() -> None:
    tower_type = TowerType(
        id="t",
        name="T",
        sprite="chaos",
        cost=10,
        base=Stats(damage=1, range=20, cooldown=10),
        cycle=(Upgrade(0, (("pierce", 5),)), Upgrade(0, (("splash", 9.0),))),
    )
    tower = build(1, tower_type, (0, 0), Vec2(0, 0))
    assert tower.stats_for_shot(0).pierce == 5
    assert tower.stats_for_shot(1).splash == 9.0
    tower.shots_fired = 1
    assert tower.stats_for_shot(0).splash == 9.0


def test_a_tower_uses_its_types_policy_unless_overridden() -> None:
    tower = build(1, make_type(), (0, 0), Vec2(0, 0))
    assert tower.target_policy == "first"
    tower.policy = "last"
    assert tower.target_policy == "last"


# --- refusing bad content ----------------------------------------------------
def test_a_tower_type_with_no_base_is_refused() -> None:
    with pytest.raises(ValueError, match="no base stats"):
        TowerType.from_dict("broken", {"cost": 1})


def test_a_misspelled_stat_is_refused_rather_than_ignored() -> None:
    with pytest.raises(ValueError, match="unknown stat"):
        TowerType.from_dict(
            "broken", {"cost": 1, "base": {"damage": 1, "range": 1, "cooldown": 1,
                                           "dammage": 9}}
        )


def test_an_unknown_upgrade_track_is_refused() -> None:
    with pytest.raises(ValueError, match="range"):
        TowerType.from_dict(
            "broken",
            {
                "cost": 1,
                "base": {"damage": 1, "range": 1, "cooldown": 1},
                "upgrades": {"range": [{"cost": 5, "range": 9}]},
            },
        )


def test_a_free_upgrade_level_is_refused() -> None:
    with pytest.raises(ValueError, match="free upgrade"):
        TowerType.from_dict(
            "broken",
            {
                "cost": 1,
                "base": {"damage": 1, "range": 1, "cooldown": 1},
                "upgrades": {"damage": [{"damage": 9}]},
            },
        )
