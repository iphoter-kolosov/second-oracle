"""Extra checks from textbook results: an AR(1) series with coefficient a has integrated time (1+a)/(1-a)."""
import numpy as np
import pytest
from emcee.autocorr import function_1d, integrated_time

N = 60_000


@pytest.mark.parametrize("a", [0.0, 0.5, 0.8])
def test_ar1_time(a):
    noise = np.random.default_rng(7).normal(size=N)
    x = np.empty(N)
    x[0] = noise[0]
    for i in range(1, N):
        x[i] = a * x[i - 1] + noise[i]
    assert integrated_time(x)[0] == pytest.approx((1 + a) / (1 - a), rel=0.1)


def test_acf_matches_direct_sum():
    x = np.array([1.0, 3.0, 2.0, 5.0, 4.0])
    d = x - x.mean()
    direct = np.array([np.sum(d[: len(d) - k] * d[k:]) for k in range(len(d))]) / np.sum(d * d)
    assert function_1d(x) == pytest.approx(direct)


def test_acf_needs_the_fft_padding():
    """Eight points fill a power of two, so without padding the FFT wraps the end of the series onto its start."""
    x = np.array([1.0, 3.0, 2.0, 5.0, 4.0, 7.0, 6.0, 9.0])
    d = x - x.mean()
    direct = np.array([np.sum(d[: len(d) - k] * d[k:]) for k in range(len(d))]) / np.sum(d * d)
    assert function_1d(x) == pytest.approx(direct)
