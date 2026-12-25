"""Radioactive decay, with the rate constant corrected after the independent check failed."""
import math


def remaining(n0: float, half_life: float, t: float) -> float:
    rate = math.log(2) / half_life
    return n0 * math.exp(-rate * t)
