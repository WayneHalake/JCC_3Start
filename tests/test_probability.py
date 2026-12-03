import pytest

from tft_sim.engine.probability import (
    MAX_EXACT_BUDGET,
    binomial_pmf,
    exact_budget_curve,
    exact_success_probability,
)
from tft_sim.models.game_config import GameConfig

NO_PURCHASE = GameConfig(purchase_costs_gold=False)
WITH_PURCHASE = GameConfig(purchase_costs_gold=True)


def test_binomial_pmf_known_values():
    assert binomial_pmf(5, 0.5, 0) == pytest.approx(1 / 32)
    assert binomial_pmf(5, 0.5, 2) == pytest.approx(10 / 32)
    assert binomial_pmf(5, 0.0, 0) == 1.0
    assert binomial_pmf(5, 1.0, 5) == 1.0
    assert binomial_pmf(5, 0.5, -1) == 0.0
    assert binomial_pmf(5, 0.5, 6) == 0.0


def test_pmf_sums_to_one():
    for probability in (0.0, 0.1, 0.35, 0.5, 0.9, 1.0):
        assert sum(binomial_pmf(5, probability, k) for k in range(6)) == pytest.approx(1.0)


def test_owned_nine_is_immediate_success():
    assert exact_success_probability(
        budget=0, owned=9, hit_probability=0.0, config=WITH_PURCHASE
    ) == 1.0


def test_zero_hit_probability_never_succeeds():
    assert exact_success_probability(
        budget=100, owned=5, hit_probability=0.0, config=WITH_PURCHASE
    ) == 0.0


def test_budget_below_refresh_cost_never_succeeds():
    assert exact_success_probability(
        budget=1, owned=5, hit_probability=0.99, config=WITH_PURCHASE
    ) == 0.0


def test_matches_binomial_tail_without_purchase_cost():
    """不扣买牌费时：R 轮后累计命中 ~ Binomial(5R, p)，成功 iff 累计 >= need。"""
    budget, refresh, probability, owned = 20, 2, 0.3, 5
    rounds = budget // refresh
    need = 9 - owned
    trials = 5 * rounds
    expected = sum(binomial_pmf(trials, probability, k) for k in range(need, trials + 1))
    actual = exact_success_probability(
        budget=budget, owned=owned, hit_probability=probability, config=NO_PURCHASE
    )
    assert actual == pytest.approx(expected, abs=1e-12)


def test_matches_binomial_tail_for_owned_eight():
    budget, refresh, probability = 20, 2, 0.4
    rounds = budget // refresh
    expected = 1.0 - binomial_pmf(5 * rounds, probability, 0)
    actual = exact_success_probability(
        budget=budget, owned=8, hit_probability=probability, config=NO_PURCHASE
    )
    assert actual == pytest.approx(expected, abs=1e-12)


def test_more_budget_never_lowers_rate():
    values = [
        exact_success_probability(
            budget=budget, owned=6, hit_probability=0.25, config=WITH_PURCHASE
        )
        for budget in range(0, 62, 2)
    ]
    assert all(later >= earlier - 1e-12 for earlier, later in zip(values, values[1:]))
    assert values[-1] > values[0]


def test_more_owned_never_lowers_rate():
    values = [
        exact_success_probability(
            budget=20, owned=owned, hit_probability=0.3, config=WITH_PURCHASE
        )
        for owned in range(0, 9)
    ]
    assert all(later >= earlier - 1e-12 for earlier, later in zip(values, values[1:]))


def test_lower_hit_probability_never_raises_rate():
    values = [
        exact_success_probability(
            budget=20, owned=5, hit_probability=probability, config=WITH_PURCHASE
        )
        for probability in (0.05, 0.1, 0.2, 0.3, 0.5, 0.8)
    ]
    assert all(later >= earlier - 1e-12 for earlier, later in zip(values, values[1:]))


def test_purchase_cost_is_never_better():
    for probability in (0.1, 0.25, 0.4, 0.6):
        paid = exact_success_probability(
            budget=20, owned=5, hit_probability=probability, config=WITH_PURCHASE
        )
        free = exact_success_probability(
            budget=20, owned=5, hit_probability=probability, config=NO_PURCHASE
        )
        assert paid <= free + 1e-12


def test_budget_curve_matches_scalar_calls():
    budgets = [0, 10, 20, 30]
    curve = exact_budget_curve(
        budgets=budgets, owned=5, hit_probability=0.35, config=WITH_PURCHASE
    )
    scalar = [
        exact_success_probability(
            budget=budget, owned=5, hit_probability=0.35, config=WITH_PURCHASE
        )
        for budget in budgets
    ]
    assert curve == pytest.approx(scalar)


def test_exact_budget_limit():
    with pytest.raises(ValueError, match="budget"):
        exact_success_probability(
            budget=MAX_EXACT_BUDGET + 1,
            owned=5,
            hit_probability=0.35,
            config=WITH_PURCHASE,
        )
