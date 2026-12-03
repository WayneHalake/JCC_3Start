"""模式 B：动态卡池的商店抽样与单局模拟。

购买/卖出策略（V1.1，用户 2026-12-03 确认）：
1. 目标棋子优先；
2. 只有目标未出现时，才购买同费用的其他英雄；
3. 同费每个英雄最多持有 2 张；
4. 同费其他棋子总手牌上限 8 张（目标棋子不占这 8 格）；
5. 金币不足时卖出同费棋子，原价返还金币并返还卡池；
6. 目标棋子不卖；不出售其他费用的棋子。

卡池口径：
- 目标棋子按该费用中的一个英雄处理；
- 同费用其余英雄各自满额，按剩余数量加权抽取；
- 同店无放回；未购买的卡视为返还，只有买下的卡永久扣除。
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..models.game_config import GameConfig, require_int
from ..models.odds_table import OddsTable
from ..models.pool_table import PoolTable


@dataclass(frozen=True)
class PoolStrategy:
    """同费卡池策略参数。"""

    buy_same_cost: bool = True
    bench_limit: int = 8
    max_copies_per_champion: int = 2

    def __post_init__(self) -> None:
        if not isinstance(self.buy_same_cost, bool):
            raise ValueError("buy_same_cost 必须为布尔值")
        require_int("bench_limit", self.bench_limit, 1)
        require_int(
            "max_copies_per_champion",
            self.max_copies_per_champion,
            1,
            self.bench_limit,
        )


@dataclass(frozen=True)
class ShopDraw:
    """一个商店中目标的命中数，以及同费用其他各英雄的命中数。"""

    target_hits: int
    other_hits: tuple[int, ...]


@dataclass(frozen=True)
class PoolSingleGameResult:
    success: bool
    gold_left: int
    owned: int
    refreshes: int
    target_remaining: int
    bench_total: int = 0
    bought_same_cost: int = 0
    sold_cards: int = 0
    max_held: int = 0


def _sample_cost_python(
    rng: np.random.Generator, level: int, odds_table: OddsTable
) -> int:
    probabilities = odds_table.cost_probabilities(level)
    roll = float(rng.random())
    cumulative = 0.0
    for cost, probability in probabilities:
        cumulative += probability
        if roll < cumulative:
            return cost
    return probabilities[-1][0]


def draw_shop(
    rng: np.random.Generator,
    *,
    level: int,
    shop_size: int,
    target_cost: int,
    target_remaining: int,
    other_remaining,
    odds_table: OddsTable,
) -> ShopDraw:
    """生成一个商店，返回目标与同费其他各英雄的命中张数。

    `other_remaining` 是「同费用、非目标」英雄的剩余张数序列。
    商店内按剩余数量无放回抽取；未购买的部分由调用方视为返还。
    """
    require_int("shop_size", shop_size, 1)
    require_int("target_cost", target_cost, 1, 5)
    require_int("target_remaining", target_remaining, 0)

    other_temp = list(other_remaining)
    for value in other_temp:
        require_int("other_remaining", value, 0)

    target_temp = target_remaining
    other_hits = [0] * len(other_temp)
    target_hits = 0

    for _ in range(shop_size):
        cost = _sample_cost_python(rng, level, odds_table)
        if cost != target_cost:
            continue
        total = target_temp + sum(other_temp)
        if total <= 0:
            continue
        roll = float(rng.random()) * total
        if roll < target_temp:
            target_hits += 1
            target_temp -= 1
            continue
        roll -= target_temp
        for index, remaining in enumerate(other_temp):
            if roll < remaining:
                other_hits[index] += 1
                other_temp[index] -= 1
                break
            roll -= remaining

    return ShopDraw(target_hits, tuple(other_hits))


def draw_shop_targets(
    rng: np.random.Generator,
    *,
    level: int,
    shop_size: int,
    target_cost: int,
    target_remaining: int,
    other_remaining,
    odds_table: OddsTable,
) -> int:
    """兼容旧接口：只返回目标棋子的命中张数。"""
    return draw_shop(
        rng,
        level=level,
        shop_size=shop_size,
        target_cost=target_cost,
        target_remaining=target_remaining,
        other_remaining=other_remaining,
        odds_table=odds_table,
    ).target_hits


def simulate_single_game_pool(
    *,
    level: int,
    budget: int,
    owned: int,
    champion_cost: int,
    others_owned: int,
    config: GameConfig,
    pool_table: PoolTable,
    odds_table: OddsTable,
    seed: int | None = None,
    rng: np.random.Generator | None = None,
    strategy: PoolStrategy | None = None,
) -> PoolSingleGameResult:
    """完整模拟一局模式 B，包含同费买牌、缺钱卖出。"""
    require_int("level", level, 1, 10)
    require_int("budget", budget, 0)
    require_int("owned", owned, 0, config.three_star_count)
    require_int("champion_cost", champion_cost, 1, 5)
    require_int("others_owned", others_owned, 0)

    active_strategy = strategy or PoolStrategy()
    need = config.three_star_count - owned
    if need <= 0:
        return PoolSingleGameResult(True, budget, owned, 0, 0)

    pool = pool_table.for_cost(champion_cost)
    target_remaining = pool.target_initial_remaining(owned, others_owned)
    if target_remaining <= 0:
        return PoolSingleGameResult(False, budget, owned, 0, 0)

    other_remaining = [pool.copies_per_champion] * (pool.champion_count - 1)
    held = [0] * (pool.champion_count - 1)
    bench_total = 0
    bought_same = 0
    sold_cards = 0

    generator = rng if rng is not None else np.random.default_rng(seed)
    gold = budget
    refreshes = 0
    max_refreshes = gold // config.refresh_cost

    def sell_until(goal_gold: int) -> None:
        nonlocal gold, bench_total, sold_cards
        if gold >= goal_gold:
            return
        for index in range(len(held)):
            while gold < goal_gold and held[index] > 0:
                held[index] -= 1
                bench_total -= 1
                other_remaining[index] += 1
                gold += champion_cost
                sold_cards += 1

    while refreshes < max_refreshes:
        if gold < config.refresh_cost:
            sell_until(config.refresh_cost)
        if gold < config.refresh_cost:
            break
        gold -= config.refresh_cost
        refreshes += 1

        draw = draw_shop(
            generator,
            level=level,
            shop_size=config.shop_size,
            target_cost=champion_cost,
            target_remaining=target_remaining,
            other_remaining=other_remaining,
            odds_table=odds_table,
        )

        if draw.target_hits > 0:
            bought = min(draw.target_hits, need)
            if config.purchase_costs_gold:
                if gold < champion_cost:
                    sell_until(champion_cost)
                bought = min(bought, gold // champion_cost)
                gold -= bought * champion_cost
            target_remaining -= bought
            owned += bought
            need -= bought
        elif active_strategy.buy_same_cost and config.purchase_costs_gold:
            # 只有目标未出现时才买同费，用剩余金币压缩同费池。
            for index, hits in enumerate(draw.other_hits):
                if hits <= 0:
                    continue
                can_buy = min(
                    hits,
                    active_strategy.max_copies_per_champion - held[index],
                    active_strategy.bench_limit - bench_total,
                    gold // champion_cost,
                )
                if can_buy > 0:
                    gold -= can_buy * champion_cost
                    held[index] += can_buy
                    bench_total += can_buy
                    other_remaining[index] -= can_buy
                    bought_same += can_buy

        if need == 0:
            return PoolSingleGameResult(
                True,
                gold,
                owned,
                refreshes,
                target_remaining,
                bench_total,
                bought_same,
                sold_cards,
                max(held) if held else 0,
            )
        if target_remaining <= 0:
            break

    return PoolSingleGameResult(
        False,
        gold,
        owned,
        refreshes,
        target_remaining,
        bench_total,
        bought_same,
        sold_cards,
        max(held) if held else 0,
    )
