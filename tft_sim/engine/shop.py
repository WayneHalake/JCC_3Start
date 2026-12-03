"""商店生成。

模式 A：每个格子独立伯努利试验，允许同一商店重复出现目标棋子。
模式 B（动态卡池）将实现同一 Shop 协议，模拟器无需改动。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

import numpy as np

from ..models.game_config import require_int, require_probability


class Shop(Protocol):
    """商店生成协议：单个商店的命中张数。"""

    shop_size: int

    def draw(self, rng: np.random.Generator) -> int:
        """生成一个商店，返回目标棋子出现的张数。"""

    def draw_many(self, rng: np.random.Generator, count: int) -> np.ndarray:
        """批量生成 count 个独立商店，返回每个商店的命中张数。"""


@dataclass(frozen=True)
class FixedProbabilityShop:
    """模式 A：固定命中概率。

    假设每个格子命中概率恒为 hit_probability，格子之间相互独立，
    命中张数服从 Binomial(shop_size, hit_probability)。
    """

    shop_size: int = 5
    hit_probability: float = 0.35

    def __post_init__(self) -> None:
        require_int("shop_size", self.shop_size, 1)
        object.__setattr__(
            self, "hit_probability", require_probability("hit_probability", self.hit_probability)
        )

    def draw(self, rng: np.random.Generator) -> int:
        return int(rng.binomial(self.shop_size, self.hit_probability))

    def draw_many(self, rng: np.random.Generator, count: int) -> np.ndarray:
        require_int("count", count, 1)
        return rng.binomial(self.shop_size, self.hit_probability, size=count)
