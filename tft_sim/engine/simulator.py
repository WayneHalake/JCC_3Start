"""模式 A 蒙特卡洛模拟器。

单预算使用 NumPy 分块向量化：把 chunk_size 条独立对局放在数组里并行推进，
每轮批量生成商店、扣费、购买、判定成功。分块之间检查取消标志并汇报进度，
因此后续接 GUI 时不会长时间阻塞界面线程。
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Callable, Sequence

import numpy as np

from ..models.game_config import GameConfig, require_int
from ..models.simulation_result import (
    SimulationReport,
    SimulationRequest,
    SimulationResult,
)
from .probability import MAX_EXACT_BUDGET, exact_success_probability
from .shop import FixedProbabilityShop, Shop
from .statistics import success_rate, wilson_interval

ProgressCallback = Callable[[int, int], None]

DEFAULT_CHUNK_SIZE = 100_000

ASSUMPTIONS: tuple[str, ...] = (
    "模式 A（简化模型）：每个商店格子的命中相互独立，命中概率由用户给定且整局不变。",
    "同一商店允许重复出现目标棋子，不检查卡池剩余数量。",
    "商店出现的目标棋子按策略全部购买，未购买的命中不会保留到下一轮。",
    "只计算刷新费与买牌费，不计利息、连胜、卖牌回款、经验或其他运营行为。",
    "其他玩家持牌、等级费用概率、卡池数量均不参与计算。",
    "达到三星所需张数即判定成功，多余命中不产生额外价值。",
)


@dataclass(frozen=True)
class SingleGameResult:
    """单局模拟结果，用于校验语义（例如成功时持有数恰好为 9）。"""

    success: bool
    gold_left: int
    owned: int
    refreshes: int


def _build_rng(seed: int | None, budget: int) -> np.random.Generator:
    """每个预算使用独立的随机流，避免不同档位之间产生相关性。"""
    entropy = None if seed is None else int(seed)
    return np.random.default_rng(np.random.SeedSequence(entropy, spawn_key=(int(budget),)))


def _build_shop(request: SimulationRequest, shop: Shop | None) -> Shop:
    if shop is not None:
        return shop
    return FixedProbabilityShop(
        shop_size=request.config.shop_size,
        hit_probability=request.hit_probability,
    )


def simulate_single_game(
    request: SimulationRequest,
    *,
    rng: np.random.Generator | None = None,
    shop: Shop | None = None,
) -> SingleGameResult:
    """完整模拟一局：每局的状态都是局部变量，不与其他对局共享。"""
    config = request.config
    generator = rng if rng is not None else _build_rng(request.seed, request.gold)
    shop_impl = _build_shop(request, shop)

    need = config.three_star_count - request.owned
    if need <= 0:
        return SingleGameResult(True, request.gold, request.owned, 0)

    gold = request.gold
    owned = request.owned
    refreshes = 0
    max_refreshes = gold // config.refresh_cost

    while refreshes < max_refreshes:
        if gold < config.refresh_cost:
            break
        gold -= config.refresh_cost
        refreshes += 1

        hits = shop_impl.draw(generator)
        bought = min(hits, need)
        if config.purchase_costs_gold:
            bought = min(bought, gold // request.champion_cost)
            gold -= bought * request.champion_cost
        owned += bought
        need -= bought

        if need == 0:
            return SingleGameResult(True, gold, owned, refreshes)

    return SingleGameResult(False, gold, owned, refreshes)


def _simulate_chunk(
    rng: np.random.Generator,
    count: int,
    *,
    budget: int,
    need: int,
    shop: Shop,
    config: GameConfig,
    champion_cost: int,
) -> int:
    """并行推进 count 条独立对局，返回成功局数。"""
    gold = np.full(count, budget, dtype=np.int64)
    remaining = np.full(count, need, dtype=np.int64)
    success = np.zeros(count, dtype=bool)

    # 每轮至少消耗 refresh_cost，轮数有限，循环必然终止。
    max_rounds = budget // config.refresh_cost
    for _ in range(max_rounds):
        active = (remaining > 0) & (gold >= config.refresh_cost)
        if not active.any():
            break
        indices = np.flatnonzero(active)

        gold[indices] -= config.refresh_cost
        hits = shop.draw_many(rng, indices.size)
        bought = np.minimum(hits, remaining[indices])
        if config.purchase_costs_gold:
            bought = np.minimum(bought, gold[indices] // champion_cost)
            gold[indices] -= bought * champion_cost
        remaining[indices] -= bought

        finished = remaining[indices] <= 0
        if finished.any():
            success[indices[finished]] = True

    return int(success.sum())


def simulate_budget(
    request: SimulationRequest,
    budget: int | None = None,
    *,
    cancel_event: threading.Event | None = None,
    progress_callback: ProgressCallback | None = None,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    shop: Shop | None = None,
    include_exact: bool = False,
) -> SimulationResult:
    """对单个金币预算执行蒙特卡洛模拟。"""
    config = request.config
    target_budget = request.gold if budget is None else budget
    require_int("budget", target_budget, 0)
    require_int("chunk_size", chunk_size, 1)

    started = time.perf_counter()
    need = request.need
    total = request.simulations

    def finish(successes: int, trials: int, cancelled: bool = False) -> SimulationResult:
        elapsed = time.perf_counter() - started
        exact = None
        if include_exact and target_budget <= MAX_EXACT_BUDGET:
            exact = exact_success_probability(
                budget=target_budget,
                owned=request.owned,
                hit_probability=request.hit_probability,
                config=config,
                champion_cost=request.champion_cost,
            )
        return SimulationResult(
            budget=target_budget,
            requested_simulations=total,
            simulations=trials,
            successes=successes,
            failures=trials - successes,
            success_rate=success_rate(successes, trials),
            confidence_interval=wilson_interval(successes, trials),
            elapsed_seconds=elapsed,
            exact_rate=exact,
            cancelled=cancelled,
            model="fixed_probability",
            assumptions=ASSUMPTIONS,
        )

    # 定义性边界：已持有足够张数，直接成功，不消耗金币。
    if need <= 0:
        if progress_callback is not None:
            progress_callback(total, total)
        return finish(total, total)

    # 金币不足以刷新一次，或命中概率为 0，成功率恒为 0。
    if target_budget < config.refresh_cost or request.hit_probability <= 0.0:
        if progress_callback is not None:
            progress_callback(0, total)
        return finish(0, total)

    rng = _build_rng(request.seed, target_budget)
    shop_impl = _build_shop(request, shop)
    successes = 0
    done = 0
    cancelled = False

    while done < total:
        if cancel_event is not None and cancel_event.is_set():
            cancelled = True
            break
        size = min(chunk_size, total - done)
        successes += _simulate_chunk(
            rng,
            size,
            budget=target_budget,
            need=need,
            shop=shop_impl,
            config=config,
            champion_cost=request.champion_cost,
        )
        done += size
        if progress_callback is not None:
            progress_callback(done, total)

    return finish(successes, done, cancelled=cancelled)


def run_simulation(
    request: SimulationRequest,
    *,
    budgets: Sequence[int] | None = None,
    cancel_event: threading.Event | None = None,
    progress_callback: ProgressCallback | None = None,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    include_exact: bool = False,
) -> SimulationReport:
    """按多个金币预算依次模拟，汇总为一份报告。

    budgets 为空时只跑 request.gold。每个预算都从同一初始状态独立开始，
    代表「如果只带这么多金币进场」，而不是在已有金币上追加。
    """
    budget_list = list(budgets) if budgets else [request.gold]
    if not budget_list:
        raise ValueError("金币预算列表不能为空")
    for value in budget_list:
        require_int("budget", value, 0)

    total_simulations = request.simulations * len(budget_list)
    overall_done = 0
    cancelled = False
    results: list[SimulationResult] = []
    started = time.perf_counter()

    for index, budget in enumerate(budget_list):
        if cancel_event is not None and cancel_event.is_set():
            cancelled = True
            break

        base = overall_done

        def forward_progress(done: int, _total: int, *, _base: int = base) -> None:
            if progress_callback is not None:
                progress_callback(_base + done, total_simulations)

        result = simulate_budget(
            request,
            budget,
            cancel_event=cancel_event,
            progress_callback=forward_progress if progress_callback is not None else None,
            chunk_size=chunk_size,
            include_exact=include_exact,
        )
        results.append(result)
        overall_done += result.simulations
        if result.cancelled:
            cancelled = True
            break

    return SimulationReport(
        request=request,
        results=tuple(results),
        total_elapsed_seconds=time.perf_counter() - started,
        model="fixed_probability",
        data_confidence=request.config.data_confidence,
        cancelled=cancelled,
    )
