"""Tests from the same author: the expected values repeat the formula under test."""
import math

import pytest
from decay import remaining


@pytest.mark.parametrize(("n0", "half_life", "t"), [(100.0, 5.0, 3.0), (1.0, 5730.0, 1000.0), (40.0, 8.0, 16.0)])
def test_matches_formula(n0: float, half_life: float, t: float) -> None:
    assert remaining(n0, half_life, t) == pytest.approx(n0 * math.exp(-math.log(2) / half_life * t))
