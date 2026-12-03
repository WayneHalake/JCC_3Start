"""模式 B（动态卡池）测试。

覆盖：卡池边界、商店抽样、单局与批量一致性、预算/等级/他人持牌单调性、
可复现、取消与进度、报告元数据。
"""

import math
import threading

import numpy as np
import pytest

from tft_sim.engine.champion_pool import (
    PoolStrategy,
    draw_shop_targets,
    simulate_single_game_pool,
)
from tft_sim.engine.pool_simulator import (
    POOL_ASSUMPTIONS,
    run_pool_simulation,
    simulate_budget_pool,
)
from tft_sim.models.game_config import GameConfig
from tft_sim.models.odds_table import OddsTable, load_odds_table
from tft_sim.models.pool_table import CostPool, PoolTable, load_pool_table
from tft_sim.models.simulation_result import SimulationRequest


@pytest.fixture(scope="module")
def pool():
    return load_pool_table()


@pytest.fixture(scope="module")
def odds():
    return load_odds_table()


def make_request(**overrides) -> SimulationRequest:
    values = {
        "level": 8,
        "gold": 30,
        "owned": 7,
        "champion_cost": 4,
        "hit_probability": 0.0,
        "simulations": 20_000,
        "config": GameConfig(),
        "seed": 42,
        "mode": "pool",
        "others_owned": 0,
    }
    values.update(overrides)
    return SimulationRequest(**values)


def tiny_pool(*, champion_count: int = 2, copies: int = 9) -> PoolTable:
    costs = {cost: CostPool(cost, 1, 1) for cost in (1, 2, 3, 4, 5)}
    costs[1] = CostPool(1, champion_count, copies)
    return PoolTable(costs=costs)


def tiny_odds() -> OddsTable:
    return OddsTable(levels={2: {1: 1.0, 2: 0.0, 3: 0.0, 4: 0.0, 5: 0.0}})


TINY_CONFIG = GameConfig(
    shop_size=1,
    refresh_cost=1,
    champion_cost=1,
    purchase_costs_gold=True,
    three_star_count=9,
)


# --- 单局边界 ---------------------------------------------------------------


def test_owned_nine_is_immediate_success(pool, odds):
    request = make_request(owned=9, gold=0, simulations=1_000)
    result = simulate_budget_pool(request, 0, pool_table=pool, odds_table=odds)
    assert result.successes == 1_000
    assert result.success_rate == 1.0

    game = simulate_single_game_pool(
        level=8,
        budget=0,
        owned=9,
        champion_cost=4,
        others_owned=0,
        config=GameConfig(),
        pool_table=pool,
        odds_table=odds,
        seed=1,
    )
    assert game.success is True
    assert game.refreshes == 0


def test_exhausted_target_never_succeeds(pool, odds):
    # 4 费每英雄 10 张，自己 8 + 其他玩家 2 = 10，目标池已空。
    request = make_request(owned=8, others_owned=2, gold=50, simulations=1_000)
    result = simulate_budget_pool(request, 50, pool_table=pool, odds_table=odds)
    assert result.success_rate == 0.0

    game = simulate_single_game_pool(
        level=8,
        budget=50,
        owned=8,
        champion_cost=4,
        others_owned=2,
        config=GameConfig(),
        pool_table=pool,
        odds_table=odds,
        seed=1,
    )
    assert game.success is False
    assert game.refreshes == 0


def test_over_holding_is_rejected(pool, odds):
    request = make_request(owned=8, others_owned=3)
    with pytest.raises(ValueError, match="超过卡池"):
        simulate_budget_pool(request, 50, pool_table=pool, odds_table=odds)


# --- 商店抽样 ---------------------------------------------------------------


def test_shop_hit_rate_matches_pool_ratio():
    pool = tiny_pool(champion_count=2, copies=9)
    odds = tiny_odds()
    rng = np.random.default_rng(1)
    n = 50_000
    hits = sum(
        draw_shop_targets(
            rng,
            level=2,
            shop_size=1,
            target_cost=1,
            target_remaining=1,
            other_remaining=[9],
            odds_table=odds,
        )
        for _ in range(n)
    )
    expected = 0.1
    sigma = math.sqrt(expected * (1 - expected) / n)
    assert abs(hits / n - expected) < 4 * sigma


def test_shop_never_exceeds_target_remaining():
    odds = tiny_odds()
    rng = np.random.default_rng(2)
    for _ in range(2_000):
        hits = draw_shop_targets(
            rng,
            level=2,
            shop_size=5,
            target_cost=1,
            target_remaining=1,
            other_remaining=[9],
            odds_table=odds,
        )
        assert 0 <= hits <= 1


def test_same_shop_can_contain_multiple_copies_of_target():
    odds = tiny_odds()
    # 目标费用池只剩 3 张目标、其他英雄为 0；同店 5 格应能出现 3 张同一目标。
    hits = draw_shop_targets(
        np.random.default_rng(9),
        level=2,
        shop_size=5,
        target_cost=1,
        target_remaining=3,
        other_remaining=[0],
        odds_table=odds,
    )
    assert hits == 3


def test_shop_respects_level_cost_probability():
    rng = np.random.default_rng(3)
    # 2 级时 4 费概率为 0，目标 4 费永远抽不到。
    hits = sum(
        draw_shop_targets(
            rng,
            level=2,
            shop_size=10,
            target_cost=4,
            target_remaining=5,
            other_remaining=[100],
            odds_table=load_odds_table(),
        )
        for _ in range(1_000)
    )
    assert hits == 0


def test_single_game_with_tiny_pool_matches_manual_probability():
    pool = tiny_pool(champion_count=2, copies=9)
    odds = tiny_odds()
    rng = np.random.default_rng(4)
    n = 10_000
    successes = 0
    for _ in range(n):
        game = simulate_single_game_pool(
            level=2,
            budget=2,  # 刷新 1 + 买牌 1
            owned=8,
            champion_cost=1,
            others_owned=0,
            config=TINY_CONFIG,
            pool_table=pool,
            odds_table=odds,
            rng=rng,
        )
        successes += game.success
    # 目标 1 张、其他 9 张，单格命中率 0.1；只有一次买得起的机会。
    sigma = math.sqrt(0.1 * 0.9 / n)
    assert abs(successes / n - 0.1) < 4 * sigma


# --- 批量与单局一致性 -------------------------------------------------------


def test_batch_matches_single_game_implementation(pool, odds):
    request = make_request(simulations=20_000)
    batch = simulate_budget_pool(request, 30, pool_table=pool, odds_table=odds)

    rng = np.random.default_rng(7)
    n = 5_000
    successes = 0
    for _ in range(n):
        game = simulate_single_game_pool(
            level=8,
            budget=30,
            owned=7,
            champion_cost=4,
            others_owned=0,
            config=GameConfig(),
            pool_table=pool,
            odds_table=odds,
            rng=rng,
        )
        successes += game.success

    sigma = math.sqrt(max(batch.success_rate * (1 - batch.success_rate), 1e-12) / n)
    assert abs(batch.success_rate - successes / n) <= max(4 * sigma, 0.005)


# --- 单调性 -----------------------------------------------------------------


def test_more_budget_never_lowers_rate(pool, odds):
    request = make_request(simulations=10_000)
    rates = [
        simulate_budget_pool(request, budget, pool_table=pool, odds_table=odds).success_rate
        for budget in (10, 20, 30, 40, 50)
    ]
    assert all(later >= earlier - 0.005 for earlier, later in zip(rates, rates[1:]))
    assert rates[-1] > rates[0]


def test_more_others_owned_never_helps(pool, odds):
    low = simulate_budget_pool(
        make_request(simulations=10_000, others_owned=0),
        50,
        pool_table=pool,
        odds_table=odds,
    )
    high = simulate_budget_pool(
        make_request(simulations=10_000, others_owned=3),
        50,
        pool_table=pool,
        odds_table=odds,
    )
    assert high.success_rate <= low.success_rate + 0.005
    assert high.success_rate == 0.0  # 7 + 3 = 10，目标池已空


def test_higher_level_helps_for_four_cost(pool, odds):
    low_level = simulate_budget_pool(
        make_request(level=5, simulations=10_000),
        50,
        pool_table=pool,
        odds_table=odds,
    )
    high_level = simulate_budget_pool(
        make_request(level=8, simulations=10_000),
        50,
        pool_table=pool,
        odds_table=odds,
    )
    assert high_level.success_rate > low_level.success_rate


# --- 可复现与顺序无关 -------------------------------------------------------


def test_same_seed_is_reproducible(pool, odds):
    first = simulate_budget_pool(make_request(simulations=5_000), 30, pool_table=pool, odds_table=odds)
    second = simulate_budget_pool(make_request(simulations=5_000), 30, pool_table=pool, odds_table=odds)
    assert first.successes == second.successes
    assert first.success_rate == second.success_rate


def test_budget_result_independent_of_order(pool, odds):
    request = make_request(simulations=5_000)
    alone = simulate_budget_pool(request, 30, pool_table=pool, odds_table=odds)
    report = run_pool_simulation(
        request, pool_table=pool, odds_table=odds, budgets=[10, 30, 50]
    )
    assert report.results[1].successes == alone.successes


# --- 取消与进度 -------------------------------------------------------------


def test_cancel_before_start(pool, odds):
    event = threading.Event()
    event.set()
    result = simulate_budget_pool(
        make_request(simulations=10_000),
        30,
        pool_table=pool,
        odds_table=odds,
        cancel_event=event,
    )
    assert result.cancelled is True
    assert result.simulations == 0


def test_progress_is_monotonic_and_complete(pool, odds):
    seen: list[tuple[int, int]] = []
    simulate_budget_pool(
        make_request(simulations=10_000),
        30,
        pool_table=pool,
        odds_table=odds,
        progress_callback=lambda done, total: seen.append((done, total)),
        chunk_size=1_000,
    )
    assert seen[-1] == (10_000, 10_000)
    assert all(later[0] >= earlier[0] for earlier, later in zip(seen, seen[1:]))


# --- 报告与参数校验 ---------------------------------------------------------


def test_report_metadata(pool, odds):
    report = run_pool_simulation(
        make_request(simulations=1_000),
        pool_table=pool,
        odds_table=odds,
        budgets=[30],
    )
    assert report.model == "pool"
    assert report.data_confidence == "assumption"
    result = report.results[0]
    assert result.assumptions == POOL_ASSUMPTIONS
    assert result.exact_rate is None
    assert result.simulations == 1_000


def test_pool_functions_require_pool_mode(pool, odds):
    request = make_request(mode="fixed")
    with pytest.raises(ValueError, match="mode"):
        simulate_budget_pool(request, 30, pool_table=pool, odds_table=odds)
    with pytest.raises(ValueError, match="mode"):
        run_pool_simulation(request, pool_table=pool, odds_table=odds)


def test_invalid_mode_and_others_owned_rejected():
    with pytest.raises(ValueError, match="mode"):
        make_request(mode="bad")
    with pytest.raises(ValueError, match="others_owned"):
        make_request(others_owned=-1)


def test_level_must_be_between_two_and_nine():
    for level in (1, 10):
        with pytest.raises(ValueError, match="level"):
            make_request(level=level)


def test_assumptions_declare_pool_model():
    joined = " ".join(POOL_ASSUMPTIONS)
    assert "动态卡池" in joined
    assert "未购买" in joined
    assert "其他玩家" in joined


def test_bench_accounting_and_limits():
    pool = tiny_pool(champion_count=6, copies=10)
    odds = tiny_odds()
    config = GameConfig(shop_size=5, refresh_cost=1, champion_cost=1)
    for seed in range(300):
        game = simulate_single_game_pool(
            level=2,
            budget=8,
            owned=5,
            champion_cost=1,
            others_owned=0,
            config=config,
            pool_table=pool,
            odds_table=odds,
            seed=seed,
        )
        assert game.bench_total == game.bought_same_cost - game.sold_cards
        assert 0 <= game.bench_total <= 8
        assert 0 <= game.max_held <= 2


def test_target_present_prevents_same_cost_purchase():
    pool = tiny_pool(champion_count=1, copies=10)
    odds = tiny_odds()
    config = GameConfig(shop_size=1, refresh_cost=1, champion_cost=1)
    game = simulate_single_game_pool(
        level=2,
        budget=2,
        owned=8,
        champion_cost=1,
        others_owned=0,
        config=config,
        pool_table=pool,
        odds_table=odds,
        seed=1,
    )
    assert game.success is True
    assert game.bought_same_cost == 0


def test_strategy_can_be_disabled():
    strategy = PoolStrategy(buy_same_cost=False)
    game = simulate_single_game_pool(
        level=8,
        budget=30,
        owned=7,
        champion_cost=4,
        others_owned=0,
        config=GameConfig(),
        pool_table=load_pool_table(),
        odds_table=load_odds_table(),
        seed=1,
        strategy=strategy,
    )
    assert game.bought_same_cost == 0
    assert game.sold_cards == 0
    assert game.bench_total == 0
