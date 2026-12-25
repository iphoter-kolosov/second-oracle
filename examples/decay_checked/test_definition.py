"""Written by a person from the definition of half-life, without looking at the code."""
import pytest
from decay import remaining


@pytest.mark.parametrize("periods", [0, 1, 2, 5])
def test_halves_every_half_life(periods: int) -> None:
    assert remaining(80.0, 5730.0, periods * 5730.0) == pytest.approx(80.0 / 2**periods)
