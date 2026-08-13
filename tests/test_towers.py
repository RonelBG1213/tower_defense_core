"""Tower content, tiers, and the cost arithmetic the economy depends on."""

from __future__ import annotations

import pytest

from tower_defense_core import config
from tower_defense_core.core.vec2 import Vec2
from tower_defense_core.game.towers import (
    SELL_REFUND,
    Tier,
    TowerType,
    build,
    load_towers,
)


def make_type(costs=(10, 20, 40)) -> TowerType:
    return TowerType(
        id="t",
        name="T",
        sprite="arrow",
        tiers=tuple(
            Tier(cost=cost, damage=5, range=50, cooldown=30) for cost in costs
        ),
    )


def test_loads_the_shipped_content() -> None:
    towers = load_towers(config.TOWERS_DATA)
    assert {"arrow", "cannon", "frost", "tesla"} == set(towers)


def test_underscore_keys_are_comments_not_towers() -> None:
    assert not any(key.startswith("_") for key in load_towers(config.TOWERS_DATA))


def test_every_shipped_tower_has_sprites_the_atlas_knows() -> None:
    for tower in load_towers(config.TOWERS_DATA).values():
        assert tower.sprite in config.SPRITE_ORDER, tower.id
        for tier in tower.tiers:
            assert tier.projectile_sprite in config.SPRITE_ORDER, tower.id


def test_every_shipped_tower_has_three_tiers() -> None:
    for tower in load_towers(config.TOWERS_DATA).values():
        assert len(tower.tiers) == 3, tower.id


def test_upgrades_never_get_worse() -> None:
    # Each tier is read wholesale rather than derived, so nothing enforces this
    # arithmetically -- it has to be checked against the data.
    for tower in load_towers(config.TOWERS_DATA).values():
        for lower, higher in zip(tower.tiers, tower.tiers[1:]):
            assert higher.damage > lower.damage, tower.id
            assert higher.range >= lower.range, tower.id
            assert higher.cooldown <= lower.cooldown, tower.id
            assert higher.cost > lower.cost, tower.id


def test_only_the_tesla_is_hitscan() -> None:
    # Flight time is what makes a runner hard to hit; removing it from anything
    # else would remove the runner's whole point.
    towers = load_towers(config.TOWERS_DATA)
    for tower_id, tower in towers.items():
        for tier in tower.tiers:
            assert tier.is_hitscan == (tower_id == "tesla"), tower_id


def test_only_the_tesla_pierces_armour() -> None:
    towers = load_towers(config.TOWERS_DATA)
    for tower_id, tower in towers.items():
        pierces = any(tier.pierce > 0 for tier in tower.tiers)
        assert pierces == (tower_id == "tesla"), tower_id


def test_only_the_frost_slows() -> None:
    towers = load_towers(config.TOWERS_DATA)
    for tower_id, tower in towers.items():
        slows = any(tier.slows for tier in tower.tiers)
        assert slows == (tower_id == "frost"), tower_id


def test_only_the_cannon_splashes() -> None:
    towers = load_towers(config.TOWERS_DATA)
    for tower_id, tower in towers.items():
        splashes = any(tier.splash > 0 for tier in tower.tiers)
        assert splashes == (tower_id == "cannon"), tower_id


# --- costs -------------------------------------------------------------------
def test_build_cost_is_the_first_tier() -> None:
    assert make_type(costs=(10, 20, 40)).build_cost == 10


def test_upgrade_cost_is_the_next_rung_and_none_at_the_top() -> None:
    tower_type = make_type(costs=(10, 20, 40))
    assert tower_type.upgrade_cost(0) == 20
    assert tower_type.upgrade_cost(1) == 40
    assert tower_type.upgrade_cost(2) is None


def test_invested_is_everything_sunk_in_so_far() -> None:
    tower_type = make_type(costs=(10, 20, 40))
    assert tower_type.invested_through(0) == 10
    assert tower_type.invested_through(2) == 70


def test_selling_refunds_a_fraction_of_everything_invested() -> None:
    # Below 1 on purpose: if selling were free, the optimal play would be to
    # re-place the whole board every wave.
    tower_type = make_type(costs=(10, 20, 40))
    assert tower_type.refund(2) == int(70 * SELL_REFUND)
    assert SELL_REFUND < 1.0


# --- live state --------------------------------------------------------------
def test_a_new_tower_starts_on_cooldown() -> None:
    # Otherwise dropping a tower on top of a creep deletes it the same tick the
    # gold leaves your hand, which is a spell rather than a defense.
    tower_type = make_type()
    tower = build(1, tower_type, (3, 4), Vec2(56, 72))
    assert tower.cooldown == tower_type.tiers[0].cooldown


def test_a_tower_reads_its_current_tier() -> None:
    tower = build(1, make_type(), (0, 0), Vec2(0, 0))
    assert tower.tier is tower.type.tiers[0]
    tower.tier_index = 2
    assert tower.tier is tower.type.tiers[2]
    assert not tower.can_upgrade
    assert tower.upgrade_cost is None


def test_range_test_uses_the_current_tier() -> None:
    tower_type = TowerType(
        id="t",
        name="T",
        sprite="arrow",
        tiers=(
            Tier(cost=10, damage=1, range=20, cooldown=10),
            Tier(cost=10, damage=1, range=60, cooldown=10),
        ),
    )
    tower = build(1, tower_type, (0, 0), Vec2(0, 0))
    assert not tower.in_range(Vec2(40, 0))
    tower.tier_index = 1
    assert tower.in_range(Vec2(40, 0))


def test_a_tower_uses_its_types_policy_unless_overridden() -> None:
    tower = build(1, make_type(), (0, 0), Vec2(0, 0))
    assert tower.target_policy == "first"
    tower.policy = "last"
    assert tower.target_policy == "last"


def test_a_tower_type_with_no_tiers_is_refused() -> None:
    with pytest.raises(ValueError, match="no tiers"):
        TowerType.from_dict("broken", {"tiers": []})
