"""模式 B：动态卡池的批量蒙特卡洛模拟。

策略（V1.1，用户 2026-12-03 确认）：
- 目标棋子优先；只有目标未出现时才买同费其他英雄；
- 同费每个英雄最多持有 2 张，同费其他棋子手牌上限 8 张；
- 金币不足时卖出同费棋子，原价返还金币并返还卡池；目标不卖。

每局独立初始化卡池；分块向量化，支持进度回调与取消。
"""

from __future__ import annotations

import threading
import time
from typing import Callable, Sequence

import numpy as np

from ..models.game_config import require_int
from ..models.odds_table import OddsTable
from ..models.pool_table import PoolTable
from ..models.simulation_result import (
    SimulationReport,
    SimulationRequest,
    SimulationResult,
)
from .champion_pool import PoolStrategy
from .statistics import success_rate, wilson_interval

ProgressCallback = Callable[[int, int], None]

DEFAULT_CHUNK_SIZE = 100_000

POOL_ASSUMPTIONS: tuple[str, ...] = (
    "模式 B（动态卡池）：每格先按等级费用表独立抽费用，再从该费用池按剩余数量加权抽具体英雄。",
    "同一商店内无放回；未购买的卡返还卡池，只有买下的棋子永久扣除；同一商店可出现多张同一英雄。",
    "只购买目标棋子；只有目标未出现时，才购买同费用的其他英雄。",
    "同费每个英雄最多持有 2 张；同费其他棋子手牌上限 8 张，目标棋子不占这 8 格。",
    "金币不足时卖出同费棋子，按原价返还金币并返还卡池；目标棋子不卖。",
    "目标棋子按该费用中的一个英雄处理，初始剩余 = 每英雄副本数 - 自己持有 - 其他玩家持有。",
    "其他英雄按满额处理，不建模其他玩家持有非目标棋子。",
    "不建模利息、连胜、出售其他费用棋子、升级、经验、妮可/复制器等机制。",
)


def _build_rng(seed: int | None, budget: int) -> np.random.Generator:
    entropy = None if seed is None else int(seed)
    return np.random.default_rng(
        np.random.SeedSequence(entropy, spawn_key=(int(budget), 7))
    )


def _cost_sampler(
    odds_table: OddsTable, level: int
) -> tuple[np.ndarray, np.ndarray]:
    probabilities = odds_table.cost_probabilities(level)
    costs = np.array([cost for cost, _ in probabilities], dtype=np.int64)
    cumulative = np.cumsum([probability for _, probability in probabilities])
    return costs, cumulative


def _draw_shop_batch(
    rng: np.random.Generator,
    *,
    level: int,
    shop_size: int,
    champion_cost: int,
    target: np.ndarray,
    other: np.ndarray,
    odds_table: OddsTable,
) -> tuple[np.ndarray, np.ndarray]:
    """批量生成商店，返回 [m] 目标命中数和 [m, K] 同费其他英雄命中数。"""
    m = target.shape[0]
    target_temp = target.copy()
    other_temp = other.copy()
    target_hits = np.zeros(m, dtype=np.int64)
    other_hits = np.zeros_like(other_temp)

    costs, cumulative = _cost_sampler(odds_table, level)
    for _ in range(shop_size):
        rolls = rng.random(m)
        slot = np.searchsorted(cumulative, rolls, side="right")
        np.minimum(slot, costs.size - 1, out=slot)
        mask = costs[slot] == champion_cost
        if not mask.any():
            continue

        indices = np.flatnonzero(mask)
        sub_target = target_temp[indices]
        sub_other = other_temp[indices]
        weights = np.concatenate([sub_target[:, None], sub_other], axis=1)
        totals = weights.sum(axis=1)
        valid = totals > 0
        if not valid.any():
            continue

        valid_indices = indices[valid]
        valid_weights = weights[valid]
        valid_totals = totals[valid]
        rolls = rng.random(valid_weights.shape[0]) * valid_totals
        cumulative_weights = np.cumsum(valid_weights, axis=1)
        hero = (cumulative_weights < rolls[:, None]).sum(axis=1)

        is_target = hero == 0
        if is_target.any():
            rows = valid_indices[is_target]
            target_temp[rows] -= 1
            target_hits[rows] += 1

        other_mask = ~is_target
        if other_mask.any():
            rows = valid_indices[other_mask]
            cols = hero[other_mask] - 1
            other_temp[rows, cols] -= 1
            other_hits[rows, cols] += 1

    return target_hits, other_hits


def _sell_to(
    gold: np.ndarray,
    held: np.ndarray,
    bench: np.ndarray,
    other: np.ndarray,
    *,
    goal_gold: int,
    champion_cost: int,
    active: np.ndarray,
) -> None:
    """对 active 的局，按英雄顺序卖出同费棋子，直到金币达到 goal_gold。"""
    for index in range(held.shape[1]):
        need_gold = np.maximum(0, goal_gold - gold)
        can_sell = np.minimum(
            held[:, index],
            (need_gold + champion_cost - 1) // champion_cost,
        )
        can_sell = np.where(active & (gold < goal_gold), can_sell, 0)
        held[:, index] -= can_sell
        bench -= can_sell
        other[:, index] += can_sell
        gold += can_sell * champion_cost


def _simulate_chunk_pool(
    rng: np.random.Generator,
    count: int,
    *,
    budget: int,
    need: int,
    target_initial: int,
    other_initial: np.ndarray,
    config,
    odds_table: OddsTable,
    level: int,
    champion_cost: int,
    strategy: PoolStrategy,
) -> int:
    gold = np.full(count, budget, dtype=np.int64)
    need_arr = np.full(count, need, dtype=np.int64)
    target = np.full(count, target_initial, dtype=np.int64)
    other = np.tile(other_initial, (count, 1)).astype(np.int64)
    held = np.zeros_like(other)
    bench = np.zeros(count, dtype=np.int64)
    success = np.zeros(count, dtype=bool)

    max_rounds = budget // config.refresh_cost
    for _ in range(max_rounds):
        active = (need_arr > 0) & (target > 0)
        if not active.any():
            break

        # 金币不足以刷新时，卖出同费棋子换刷新费。
        _sell_to(
            gold,
            held,
            bench,
            other,
            goal_gold=config.refresh_cost,
            champion_cost=champion_cost,
            active=active,
        )
        can_refresh = active & (gold >= config.refresh_cost)
        if not can_refresh.any():
            break

        indices = np.flatnonzero(can_refresh)
        gold[indices] -= config.refresh_cost

        target_hits, other_hits = _draw_shop_batch(
            rng,
            level=level,
            shop_size=config.shop_size,
            champion_cost=champion_cost,
            target=target[indices],
            other=other[indices],
            odds_table=odds_table,
        )

        # 购买目标：目标出现时优先买目标，必要时卖同费棋子凑钱。
        if config.purchase_costs_gold:
            has_target = target_hits > 0
            if has_target.any():
                sell_mask = np.zeros(count, dtype=bool)
                sell_mask[indices[has_target]] = True
                _sell_to(
                    gold,
                    held,
                    bench,
                    other,
                    goal_gold=champion_cost,
                    champion_cost=champion_cost,
                    active=sell_mask,
                )
            bought = np.minimum(target_hits, need_arr[indices])
            bought = np.minimum(bought, gold[indices] // champion_cost)
            gold[indices] -= bought * champion_cost
        else:
            bought = np.minimum(target_hits, need_arr[indices])

        target[indices] -= bought
        need_arr[indices] -= bought

        # 只有目标未出现时，才买同费其他英雄。
        if strategy.buy_same_cost and config.purchase_costs_gold:
            no_target = (target_hits == 0) & (need_arr[indices] > 0)
            if no_target.any():
                for index in range(other.shape[1]):
                    can_buy = np.minimum.reduce(
                        [
                            other_hits[:, index],
                            strategy.max_copies_per_champion - held[indices, index],
                            strategy.bench_limit - bench[indices],
                            gold[indices] // champion_cost,
                        ]
                    )
                    can_buy = np.where(no_target, np.maximum(can_buy, 0), 0)
                    gold[indices] -= can_buy * champion_cost
                    held[indices, index] += can_buy
                    bench[indices] += can_buy
                    other[indices, index] -= can_buy

        finished = need_arr[indices] <= 0
        if finished.any():
            success[indices[finished]] = True

    return int(success.sum())


def simulate_budget_pool(
    request: SimulationRequest,
    budget: int | None = None,
    *,
    pool_table: PoolTable,
    odds_table: OddsTable,
    strategy: PoolStrategy | None = None,
    cancel_event: threading.Event | None = None,
    progress_callback: ProgressCallback | None = None,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
) -> SimulationResult:
    """对单个金币预算执行模式 B 蒙特卡洛。"""
    if request.mode != "pool":
        raise ValueError("simulate_budget_pool 需要 request.mode == 'pool'")

    config = request.config
    target_budget = request.gold if budget is None else budget
    require_int("budget", target_budget, 0)
    require_int("chunk_size", chunk_size, 1)

    active_strategy = strategy or PoolStrategy()
    total = request.simulations
    need = request.need
    started = time.perf_counter()

    def finish(successes: int, trials: int, cancelled: bool = False) -> SimulationResult:
        elapsed = time.perf_counter() - started
        return SimulationResult(
            budget=target_budget,
            requested_simulations=total,
            simulations=trials,
            successes=successes,
            failures=trials - successes,
            success_rate=success_rate(successes, trials),
            confidence_interval=wilson_interval(successes, trials),
            elapsed_seconds=elapsed,
            exact_rate=None,
            cancelled=cancelled,
            model="pool",
            assumptions=POOL_ASSUMPTIONS,
        )

    if need <= 0:
        if progress_callback is not None:
            progress_callback(total, total)
        return finish(total, total)

    pool = pool_table.for_cost(request.champion_cost)
    target_initial = pool.target_initial_remaining(request.owned, request.others_owned)
    if target_initial <= 0 or target_budget < config.refresh_cost:
        if progress_callback is not None:
            progress_callback(0, total)
        return finish(0, total)

    other_initial = np.full(
        pool.champion_count - 1,
        pool.copies_per_champion,
        dtype=np.int64,
    )
    rng = _build_rng(request.seed, target_budget)

    successes = 0
    done = 0
    cancelled = False
    while done < total:
        if cancel_event is not None and cancel_event.is_set():
            cancelled = True
            break
        size = min(chunk_size, total - done)
        successes += _simulate_chunk_pool(
            rng,
            size,
            budget=target_budget,
            need=need,
            target_initial=target_initial,
            other_initial=other_initial,
            config=config,
            odds_table=odds_table,
            level=request.level,
            champion_cost=request.champion_cost,
            strategy=active_strategy,
        )
        done += size
        if progress_callback is not None:
            progress_callback(done, total)

    return finish(successes, done, cancelled=cancelled)


def _combined_confidence(pool_table: PoolTable, odds_table: OddsTable) -> str:
    if (
        pool_table.data_confidence == "official"
        and odds_table.data_confidence == "official"
    ):
        return "official"
    return "assumption"


def run_pool_simulation(
    request: SimulationRequest,
    *,
    pool_table: PoolTable,
    odds_table: OddsTable,
    strategy: PoolStrategy | None = None,
    budgets: Sequence[int] | None = None,
    cancel_event: threading.Event | None = None,
    progress_callback: ProgressCallback | None = None,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
) -> SimulationReport:
    """按多个金币预算依次执行模式 B 模拟。"""
    if request.mode != "pool":
        raise ValueError("run_pool_simulation 需要 request.mode == 'pool'")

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

    for budget in budget_list:
        if cancel_event is not None and cancel_event.is_set():
            cancelled = True
            break

        base = overall_done

        def forward_progress(done: int, _total: int, *, _base: int = base) -> None:
            if progress_callback is not None:
                progress_callback(_base + done, total_simulations)

        result = simulate_budget_pool(
            request,
            budget,
            pool_table=pool_table,
            odds_table=odds_table,
            strategy=strategy,
            cancel_event=cancel_event,
            progress_callback=forward_progress if progress_callback is not None else None,
            chunk_size=chunk_size,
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
        model="pool",
        data_confidence=_combined_confidence(pool_table, odds_table),
        cancelled=cancelled,
    )
