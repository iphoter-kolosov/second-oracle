"""Radioactive decay, as a model might plausibly write it. The rate constant is wrong on purpose."""
import math


def remaining(n0: float, half_life: float, t: float) -> float:
    rate = 1 / half_life
    return n0 * math.exp(-rate * t)
