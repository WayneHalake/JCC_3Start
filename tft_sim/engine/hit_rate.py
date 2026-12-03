"""把「等级 → 费用」概率换算成「目标棋子」的单格命中率。

公式：
    p(目标棋子) = P(单格出该费用) × 目标棋子占该费用池的比例

占比有两种来源：
1. 用户直接给出 target_share（最灵活，不做假设）；
2. 用户给出该费用的棋子种类数 champions_of_cost，按均匀分布取 1/N。

这只是模式 A 的命中率估算，不建模卡池剩余量；完整卡池需要模式 B。
"""

from __future__ import annotations

from dataclasses import dataclass

from ..models.game_config import require_int, require_probability
from ..models.odds_table import OddsTable


@dataclass(frozen=True)
class HitRateEstimate:
    level: int
    cost: int
    cost_probability: float
    target_share: float
    hit_probability: float
    basis: str
    champions_of_cost: int | None = None

    def describe(self) -> str:
        if self.basis == "uniform_cost_pool":
            detail = (
                f"按该费用 {self.champions_of_cost} 种棋子均匀分布"
                f"（占比 {self.target_share:.2%}）"
            )
        else:
            detail = f"目标棋子占比 {self.target_share:.2%}"
        return (
            f"命中率推算：{self.level} 级 {self.cost} 费单格概率 "
            f"{self.cost_probability:.2%} × {detail} = {self.hit_probability:.3%}"
        )


def estimate_hit_probability(
    *,
    level: int,
    cost: int,
    odds_table: OddsTable,
    target_share: float | None = None,
    champions_of_cost: int | None = None,
) -> HitRateEstimate:
    """根据等级费用表与目标占比，估算单格命中目标棋子的概率。"""
    if target_share is not None and champions_of_cost is not None:
        raise ValueError("target_share 与 champions_of_cost 只能提供其中一个")

    cost_probability = odds_table.cost_probability(level, cost)

    if target_share is not None:
        share = require_probability("target_share", target_share)
        if share <= 0.0:
            raise ValueError("target_share 必须大于 0")
        basis = "target_share"
        champions = None
    elif champions_of_cost is not None:
        champions = require_int("champions_of_cost", champions_of_cost, 1)
        share = 1.0 / champions
        basis = "uniform_cost_pool"
    else:
        raise ValueError("需要提供 target_share 或 champions_of_cost 来估算目标棋子占比")

    hit_probability = min(1.0, max(0.0, cost_probability * share))
    return HitRateEstimate(
        level=level,
        cost=cost,
        cost_probability=cost_probability,
        target_share=share,
        hit_probability=hit_probability,
        basis=basis,
        champions_of_cost=champions,
    )
