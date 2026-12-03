import pytest

from tft_sim.engine.statistics import success_rate, wilson_interval


def test_known_wilson_value():
    low, high = wilson_interval(50, 100)
    assert low == pytest.approx(0.4038, abs=0.002)
    assert high == pytest.approx(0.5962, abs=0.002)


@pytest.mark.parametrize(
    "successes, trials",
    [(0, 1), (0, 10), (1, 10), (5, 10), (9, 10), (10, 10), (9723, 20000)],
)
def test_interval_contains_estimate_and_stays_in_range(successes, trials):
    point = successes / trials
    low, high = wilson_interval(successes, trials)
    assert 0.0 <= low <= point <= high <= 1.0


def test_zero_trials_returns_zero_interval():
    assert wilson_interval(0, 0) == (0.0, 0.0)


def test_interval_shrinks_with_more_trials():
    width_small = wilson_interval(500, 1000)
    width_large = wilson_interval(5000, 10000)
    assert (width_large[1] - width_large[0]) < (width_small[1] - width_small[0])


def test_success_rate():
    assert success_rate(0, 10) == 0.0
    assert success_rate(10, 10) == 1.0
    assert success_rate(0, 0) == 0.0
    with pytest.raises(ValueError):
        success_rate(-1, 10)
    with pytest.raises(ValueError):
        success_rate(11, 10)


def test_invalid_wilson_inputs():
    with pytest.raises(ValueError):
        wilson_interval(11, 10)
    with pytest.raises(ValueError):
        wilson_interval(5, 10, z=0)
