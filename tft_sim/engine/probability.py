"""模式 A 的理论精确解。

状态只有 (还需要的张数, 当前金币)，每轮命中张数服从
Binomial(shop_size, hit_probability)，因此可以用动态规划精确计算成功率，
不需要抽样。它既是蒙特卡洛的校验基准，也可以直接用来画预算-成功率曲线。
"""

from __future__ import annotations

import math

from ..models.game_config import GameConfig, require_int, require_probability

MAX_EXACT_BUDGET = 200_000


def binomial_pmf(trials: int, probability: float, successes: int) -> float:
    """P(X = successes)，X ~ Binomial(trials, probability)。"""
    if successes < 0 or successes > trials:
        return 0.0
    if probability <= 0.0:
        return 1.0 if successes == 0 else 0.0
    if probability >= 1.0:
        return 1.0 if successes == trials else 0.0
    return (
        math.comb(trials, successes)
        * probability**successes
        * (1.0 - probability) ** (trials - successes)
    )


def exact_success_probability(
    *,
    budget: int,
    owned: int,
    hit_probability: float,
    config: GameConfig,
    champion_cost: int | None = None,
) -> float:
    """在模式 A 假设下计算追三星成功率的理论值。

    与模拟器共用同一套口径：refresh_cost、shop_size、champion_cost、
    purchase_costs_gold 均取自 config（champion_cost 可显式覆盖）。
    """
    require_int("budget", budget, 0, MAX_EXACT_BUDGET)
    require_int("owned", owned, 0, config.three_star_count)
    probability = require_probability("hit_probability", hit_probability)
    cost = config.champion_cost if champion_cost is None else require_int(
        "champion_cost", champion_cost, 1, 5
    )

    need = max(0, config.three_star_count - owned)
    if need == 0:
        return 1.0
    if probability <= 0.0:
        return 0.0
    if budget < config.refresh_cost:
        return 0.0

    pmf = [binomial_pmf(config.shop_size, probability, k) for k in range(config.shop_size + 1)]
    purchase_costs_gold = config.purchase_costs_gold
    refresh_cost = config.refresh_cost

    # dp[remaining][gold]：还差 remaining 张、手上 gold 金币时的成功率。
    dp = [[0.0] * (budget + 1) for _ in range(need + 1)]
    for gold in range(refresh_cost, budget + 1):
        available = gold - refresh_cost
        for remaining in range(1, need + 1):
            total = 0.0
            for hits, weight in enumerate(pmf):
                if weight == 0.0:
                    continue
                bought = min(hits, remaining)
                if purchase_costs_gold:
                    bought = min(bought, available // cost)
                left = remaining - bought
                if left == 0:
                    total += weight
                else:
                    spent = bought * cost if purchase_costs_gold else 0
                    total += weight * dp[left][available - spent]
            dp[remaining][gold] = total

    return min(1.0, max(0.0, dp[need][budget]))


def exact_budget_curve(
    *,
    budgets: list[int],
    owned: int,
    hit_probability: float,
    config: GameConfig,
    champion_cost: int | None = None,
) -> list[float]:
    """批量计算多个预算档位的理论成功率（供后续图表使用）。"""
    return [
        exact_success_probability(
            budget=budget,
            owned=owned,
            hit_probability=hit_probability,
            config=config,
            champion_cost=champion_cost,
        )
        for budget in budgets
    ]
