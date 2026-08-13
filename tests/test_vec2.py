"""Vector maths. Ported wholesale, so these tests exist to prove the port, not
to re-litigate the design."""

from __future__ import annotations

import math

import pytest

from tower_defense_core.core.vec2 import ZERO, Vec2, angle_difference, from_angle


def test_arithmetic() -> None:
    assert Vec2(1, 2) + Vec2(3, 4) == Vec2(4, 6)
    assert Vec2(3, 4) - Vec2(1, 1) == Vec2(2, 3)
    assert Vec2(2, 3) * 2 == Vec2(4, 6)
    assert 2 * Vec2(2, 3) == Vec2(4, 6)
    assert Vec2(4, 6) / 2 == Vec2(2, 3)
    assert -Vec2(1, -2) == Vec2(-1, 2)


def test_unpacks_and_compares_by_value() -> None:
    x, y = Vec2(3.0, 4.0)
    assert (x, y) == (3.0, 4.0)
    assert Vec2(1, 2) == Vec2(1, 2)


def test_measurement() -> None:
    assert Vec2(3, 4).length() == pytest.approx(5.0)
    assert Vec2(3, 4).length_sq() == pytest.approx(25.0)
    assert Vec2(1, 0).dot(Vec2(0, 1)) == pytest.approx(0.0)
    assert Vec2(0, 0).distance_to(Vec2(3, 4)) == pytest.approx(5.0)


def test_zero_length_normalises_to_zero_rather_than_raising() -> None:
    # Every caller would otherwise need this guard; a tower sitting exactly on
    # its target is an ordinary tick, not an error.
    assert ZERO.normalized() == ZERO
    assert ZERO.is_zero()
    assert not Vec2(0.001, 0).is_zero()


def test_normalized_and_with_length() -> None:
    assert Vec2(0, 5).normalized() == pytest.approx(Vec2(0, 1))
    assert Vec2(3, 4).with_length(10).length() == pytest.approx(10.0)


def test_clamped_only_shortens() -> None:
    assert Vec2(1, 0).clamped(5) == Vec2(1, 0)
    assert Vec2(10, 0).clamped(5) == pytest.approx(Vec2(5, 0))


def test_angles_run_the_way_screen_space_does() -> None:
    assert Vec2(1, 0).angle() == pytest.approx(0.0)
    # +y is a quarter turn *down*, because y grows downward on a surface.
    assert Vec2(0, 1).angle() == pytest.approx(math.pi / 2)
    assert from_angle(0.0) == pytest.approx(Vec2(1, 0))


def test_angle_difference_wraps_the_short_way() -> None:
    # The whole reason this function exists: 350 and 10 degrees are 20 apart.
    a, b = math.radians(350), math.radians(10)
    assert angle_difference(a, b) == pytest.approx(math.radians(20))
    assert angle_difference(b, a) == pytest.approx(math.radians(-20))


def test_lerp_and_rounded() -> None:
    assert Vec2(0, 0).lerp(Vec2(10, 20), 0.5) == pytest.approx(Vec2(5, 10))
    assert Vec2(1.4, 1.6).rounded() == (1, 2)
