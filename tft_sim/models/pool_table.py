"""卡池规模数据：每个费用的英雄数量与每个英雄的副本数。

数据口径（用户 2026-12-03 确认）：
- `champion_count`：该费用有多少个英雄；
- `copies_per_champion`：每个英雄在卡池中有多少张；
- 该费用池总张数 = champion_count × copies_per_champion。

模式 B 的目标棋子按「该费用中的一个英雄」处理：
- 目标初始剩余 = copies_per_champion - 自己持有 - 其他玩家持有；
- 其他英雄按满额处理（不建模其他人持有非目标棋子）。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any

from .game_config import ALLOWED_DATA_CONFIDENCE, require_int

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_POOL_PATH = _PROJECT_ROOT / "data" / "champion_pool.json"

EXPECTED_COSTS = (1, 2, 3, 4, 5)


@dataclass(frozen=True)
class CostPool:
    cost: int
    champion_count: int
    copies_per_champion: int

    def __post_init__(self) -> None:
        require_int("cost", self.cost, 1, 5)
        require_int("champion_count", self.champion_count, 1)
        require_int("copies_per_champion", self.copies_per_champion, 1)

    @property
    def total_copies(self) -> int:
        return self.champion_count * self.copies_per_champion

    def target_initial_remaining(self, owned: int, others_owned: int) -> int:
        """目标英雄的初始剩余张数（自己和其他玩家已持有都从池中扣除）。"""
        require_int("owned", owned, 0)
        require_int("others_owned", others_owned, 0)
        remaining = self.copies_per_champion - owned - others_owned
        if remaining < 0:
            raise ValueError(
                f"{self.cost} 费目标棋子持有总数超过卡池："
                f"每英雄 {self.copies_per_champion} 张，"
                f"自己持有 {owned}，其他玩家持有 {others_owned}"
            )
        return remaining

    def other_initial_remaining(self) -> int:
        """该费用中其他英雄的初始剩余总张数（按满额处理）。"""
        return (self.champion_count - 1) * self.copies_per_champion


@dataclass(frozen=True)
class PoolTable:
    costs: dict[int, CostPool]
    source: str = ""
    game_version: str = "unverified"
    data_confidence: str = "assumption"
    retrieved_at: str = ""

    def __post_init__(self) -> None:
        if not self.costs:
            raise ValueError("卡池数据不能为空")
        if set(self.costs) != set(EXPECTED_COSTS):
            raise ValueError(f"卡池数据必须覆盖 {list(EXPECTED_COSTS)} 费")
        if self.data_confidence not in ALLOWED_DATA_CONFIDENCE:
            raise ValueError(
                f"data_confidence 必须是 {ALLOWED_DATA_CONFIDENCE} 之一，"
                f"当前为 {self.data_confidence!r}"
            )

    @property
    def total_copies(self) -> int:
        return sum(pool.total_copies for pool in self.costs.values())

    def for_cost(self, cost: int) -> CostPool:
        require_int("cost", cost, 1, 5)
        return self.costs[cost]

    def describe(self) -> str:
        parts = [
            f"{cost} 费 {pool.champion_count}×{pool.copies_per_champion}={pool.total_copies}"
            for cost, pool in sorted(self.costs.items())
        ]
        return (
            "卡池：" + "、".join(parts) + f"；合计 {self.total_copies} 张 | "
            f"来源 {self.source or '未注明'} | 版本 {self.game_version} | "
            f"可信度 {self.data_confidence}"
        )


def load_pool_table(path: str | Path | None = None) -> PoolTable:
    table_path = Path(path) if path is not None else DEFAULT_POOL_PATH
    if not table_path.exists():
        raise ValueError(f"卡池数据文件不存在：{table_path}")
    try:
        raw = json.loads(table_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"卡池数据不是合法 JSON：{table_path}（{exc}）") from exc
    return parse_pool_table(raw)


def parse_pool_table(raw: dict[str, Any]) -> PoolTable:
    if not isinstance(raw, dict):
        raise ValueError("卡池数据必须为 JSON 对象")
    rows = raw.get("costs")
    if not isinstance(rows, list) or not rows:
        raise ValueError("卡池数据必须包含非空的 costs 数组")

    costs: dict[int, CostPool] = {}
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("costs 中的每一项都必须为对象")
        cost = require_int("cost", row.get("cost"), 1, 5)
        if cost in costs:
            raise ValueError(f"{cost} 费重复出现")
        pool = CostPool(
            cost=cost,
            champion_count=require_int("champion_count", row.get("champion_count"), 1),
            copies_per_champion=require_int(
                "copies_per_champion", row.get("copies_per_champion"), 1
            ),
        )
        declared_total = row.get("total_copies")
        if declared_total is not None:
            if declared_total != pool.total_copies:
                raise ValueError(
                    f"{cost} 费的 total_copies 不一致："
                    f"声明 {declared_total}，实际 {pool.total_copies}"
                )
        costs[cost] = pool

    table = PoolTable(
        costs=costs,
        source=str(raw.get("source", "")),
        game_version=str(raw.get("game_version", "unverified")),
        data_confidence=str(raw.get("data_confidence", "assumption")),
        retrieved_at=str(raw.get("retrieved_at", "")),
    )
    declared_total_all = raw.get("total_copies_all")
    if declared_total_all is not None and declared_total_all != table.total_copies:
        raise ValueError(
            f"total_copies_all 不一致：声明 {declared_total_all}，实际 {table.total_copies}"
        )
    return table
