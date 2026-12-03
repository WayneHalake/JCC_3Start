import json
import math
import threading

import pytest

from tft_sim.engine.simulator import (
    ASSUMPTIONS,
    run_simulation,
    simulate_budget,
    simulate_single_game,
)
from tft_sim.models.game_config import GameConfig
from tft_sim.models.simulation_result import SimulationRequest


def make_request(**overrides) -> SimulationRequest:
    values = {
        "level": 8,
        "gold": 50,
        "owned": 5,
        "champion_cost": 4,
        "hit_probability": 0.35,
        "simulations": 50_000,
        "config": GameConfig(),
        "seed": 42,
    }
    values.update(overrides)
    return SimulationRequest(**values)


def tolerance(exact_rate: float, trials: int) -> float:
    sigma = math.sqrt(max(exact_rate * (1.0 - exact_rate), 0.0) / trials)
    return max(4.0 * sigma, 0.002)


# --- T1 / T2 / T3：定义性边界 ------------------------------------------------


def test_owned_nine_is_automatic_success():
    result = simulate_budget(make_request(owned=9, gold=0, simulations=1_000))
    assert result.successes == 1_000
    assert result.failures == 0
    assert result.success_rate == 1.0


def test_zero_probability_never_succeeds():
    result = simulate_budget(make_request(hit_probability=0.0, simulations=1_000))
    assert result.success_rate == 0.0
    assert result.successes == 0


def test_insufficient_gold_for_refresh_never_succeeds():
    result = simulate_budget(make_request(gold=1, owned=5, simulations=1_000))
    assert result.success_rate == 0.0
    game = simulate_single_game(make_request(gold=1, owned=5, seed=1))
    assert game.success is False
    assert game.refreshes == 0
    assert game.gold_left == 1


# --- T4：已持有 8 张只需 1 张 -------------------------------------------------


def test_owned_eight_needs_exactly_one():
    result = simulate_budget(
        make_request(owned=8, gold=200, hit_probability=0.5, simulations=2_000)
    )
    assert result.success_rate > 0.9
    for seed in range(30):
        game = simulate_single_game(
            make_request(owned=8, gold=200, hit_probability=0.5, seed=seed)
        )
        if game.success:
            assert game.owned == 9
            assert game.gold_left >= 0


# --- T5：预算单调性 ----------------------------------------------------------


def test_more_budget_never_lowers_simulated_rate():
    request = make_request(owned=7, hit_probability=0.2, simulations=20_000)
    rates = [simulate_budget(request, budget).success_rate for budget in (0, 10, 20, 40, 80)]
    assert all(later >= earlier - 0.01 for earlier, later in zip(rates, rates[1:]))
    assert rates[-1] > rates[0]


def test_more_budget_never_lowers_exact_rate():
    from tft_sim.engine.probability import exact_success_probability

    values = [
        exact_success_probability(
            budget=budget, owned=7, hit_probability=0.2, config=GameConfig()
        )
        for budget in (0, 10, 20, 40, 80)
    ]
    assert all(later >= earlier - 1e-12 for earlier, later in zip(values, values[1:]))


# --- T6：所需张数越少，成功率越高 -------------------------------------------


def test_more_owned_never_lowers_simulated_rate():
    rates = [
        simulate_budget(make_request(owned=owned, gold=20, simulations=20_000)).success_rate
        for owned in (3, 5, 7, 8)
    ]
    assert all(later >= earlier - 0.01 for earlier, later in zip(rates, rates[1:]))


# --- T7：每局独立、可复现 ----------------------------------------------------


def test_same_seed_is_reproducible():
    first = simulate_budget(make_request(simulations=20_000), 20)
    second = simulate_budget(make_request(simulations=20_000), 20)
    assert (first.successes, first.success_rate) == (second.successes, second.success_rate)


def test_budget_result_independent_of_run_order():
    request = make_request(simulations=20_000)
    alone = simulate_budget(request, 20)
    report = run_simulation(request, budgets=[10, 20, 40])
    middle = report.results[1]
    assert middle.successes == alone.successes
    assert middle.success_rate == alone.success_rate


# --- T8：与精确解一致 --------------------------------------------------------


def test_monte_carlo_matches_exact_solution():
    request = make_request(
        owned=5, gold=20, hit_probability=0.4, simulations=200_000, seed=7
    )
    result = simulate_budget(request, include_exact=True)
    assert result.exact_rate is not None
    assert abs(result.success_rate - result.exact_rate) <= tolerance(
        result.exact_rate, result.simulations
    )


# --- T9：输入异常 ------------------------------------------------------------


@pytest.mark.parametrize(
    "overrides, field",
    [
        ({"level": 1}, "level"),
        ({"level": 10}, "level"),
        ({"gold": -1}, "gold"),
        ({"owned": 10}, "owned"),
        ({"owned": -1}, "owned"),
        ({"champion_cost": 0}, "champion_cost"),
        ({"champion_cost": 6}, "champion_cost"),
        ({"hit_probability": -0.1}, "hit_probability"),
        ({"hit_probability": 1.1}, "hit_probability"),
        ({"hit_probability": float("nan")}, "hit_probability"),
        ({"simulations": 0}, "simulations"),
        ({"seed": -1}, "seed"),
    ],
)
def test_invalid_request_rejected(overrides, field):
    with pytest.raises(ValueError, match=field):
        make_request(**overrides)


def test_non_integer_gold_rejected():
    with pytest.raises(ValueError, match="gold"):
        make_request(gold=10.5)


# --- T10：取消 ---------------------------------------------------------------


def test_cancel_before_start():
    request = make_request(simulations=10_000)
    event = threading.Event()
    event.set()
    result = simulate_budget(request, cancel_event=event)
    assert result.cancelled is True
    assert result.simulations == 0
    assert result.success_rate == 0.0


def test_cancel_during_run_keeps_partial_stats():
    request = make_request(simulations=100_000)
    event = threading.Event()

    def cancel_after_first_chunk(_done, _total):
        event.set()

    result = simulate_budget(
        request,
        cancel_event=event,
        progress_callback=cancel_after_first_chunk,
        chunk_size=1_000,
    )
    assert result.cancelled is True
    assert 0 < result.simulations < 100_000
    assert result.successes <= result.simulations
    assert result.failures == result.simulations - result.successes


def test_cancel_stops_remaining_budgets():
    request = make_request(simulations=10_000)
    event = threading.Event()
    event.set()
    report = run_simulation(request, budgets=[10, 20, 30], cancel_event=event)
    assert report.cancelled is True
    assert report.results == ()


# --- T11：进度 ---------------------------------------------------------------


def test_progress_is_monotonic_and_complete():
    request = make_request(simulations=10_000)
    seen: list[tuple[int, int]] = []
    simulate_budget(
        request,
        20,
        progress_callback=lambda done, total: seen.append((done, total)),
        chunk_size=1_000,
    )
    assert seen[0] == (1_000, 10_000)
    assert seen[-1] == (10_000, 10_000)
    assert all(later[0] >= earlier[0] for earlier, later in zip(seen, seen[1:]))


def test_progress_spans_all_budgets():
    request = make_request(simulations=10_000)
    seen: list[tuple[int, int]] = []
    run_simulation(
        request,
        budgets=[20, 40],
        progress_callback=lambda done, total: seen.append((done, total)),
        chunk_size=5_000,
    )
    assert seen[-1] == (20_000, 20_000)
    assert all(later[0] >= earlier[0] for earlier, later in zip(seen, seen[1:]))


# --- T14：购买扣费口径 -------------------------------------------------------


def test_purchase_cost_cannot_increase_rate():
    paid = make_request(
        config=GameConfig(purchase_costs_gold=True), gold=20, owned=5, simulations=50_000
    )
    free = make_request(
        config=GameConfig(purchase_costs_gold=False), gold=20, owned=5, simulations=50_000
    )
    paid_result = simulate_budget(paid, include_exact=True)
    free_result = simulate_budget(free, include_exact=True)
    assert paid_result.success_rate <= free_result.success_rate
    assert abs(paid_result.success_rate - paid_result.exact_rate) <= tolerance(
        paid_result.exact_rate, paid_result.simulations
    )
    assert abs(free_result.success_rate - free_result.exact_rate) <= tolerance(
        free_result.exact_rate, free_result.simulations
    )


# --- T16：结果可序列化 -------------------------------------------------------


def test_report_is_json_serializable_and_complete():
    report = run_simulation(
        make_request(simulations=1_000), budgets=[10, 20], include_exact=True
    )
    payload = report.to_dict()
    text = json.dumps(payload, ensure_ascii=False)
    assert "confidence_interval" in text
    assert len(payload["results"]) == 2
    assert payload["model"] == "fixed_probability"
    assert payload["data_confidence"] == "assumption"
    assert payload["request"]["simulations"] == 1_000


def test_assumptions_declare_simplified_model():
    joined = " ".join(ASSUMPTIONS)
    assert "简化模型" in joined
    assert "卡池" in joined
    assert "其他玩家" in joined
