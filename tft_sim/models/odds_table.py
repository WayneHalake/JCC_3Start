"""等级-费用概率表。

表的口径：**单个商店格子**出现某费用的概率，每级之和为 1。
它不区分具体棋子；目标棋子还要乘以「占该费用池的比例」才能得到命中率。

数据来源与可信度见 data/odds_by_level.json 的元数据，默认标为 assumption，
核实前不得当作官方数据。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .game_config import ALLOWED_DATA_CONFIDENCE, require_int, require_probability

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_ODDS_PATH = _PROJECT_ROOT / "data" / "odds_by_level.json"

EXPECTED_COST_BUCKETS = (1, 2, 3, 4, 5)


@dataclass(frozen=True)
class OddsTable:
    """等级 → 各费用单格概率。"""

    levels: dict[int, dict[int, float]]
    source: str = ""
    game_version: str = "unverified"
    data_confidence: str = "assumption"
    retrieved_at: str = ""

    def __post_init__(self) -> None:
        if not self.levels:
            raise ValueError("等级费用概率表不能为空")
        if self.data_confidence not in ALLOWED_DATA_CONFIDENCE:
            raise ValueError(
                f"data_confidence 必须是 {ALLOWED_DATA_CONFIDENCE} 之一，"
                f"当前为 {self.data_confidence!r}"
            )
        for level, odds in self.levels.items():
            require_int("level", level, 1, 10)
            if set(odds) != set(EXPECTED_COST_BUCKETS):
                raise ValueError(f"等级 {level} 必须包含 1-5 费的概率")
            total = 0.0
            for cost, value in odds.items():
                require_probability(f"odds[{level}][{cost}]", value)
                total += value
            if abs(total - 1.0) > 1e-9:
                raise ValueError(f"等级 {level} 的概率之和必须为 1，当前为 {total!r}")

    def cost_probability(self, level: int, cost: int) -> float:
        """返回该等级下，单个商店格子出现指定费用的概率。"""
        require_int("level", level, 1, 10)
        require_int("cost", cost, 1, 5)
        if level not in self.levels:
            covered = ", ".join(str(item) for item in sorted(self.levels))
            raise ValueError(f"等级 {level} 的费用概率缺失，当前仅覆盖 {covered} 级")
        return self.levels[level][cost]

    def cost_probabilities(self, level: int) -> tuple[tuple[int, float], ...]:
        """返回按费用升序排列的 (费用, 单格概率)，供抽样使用。"""
        require_int("level", level, 1, 10)
        if level not in self.levels:
            covered = ", ".join(str(item) for item in sorted(self.levels))
            raise ValueError(f"等级 {level} 的费用概率缺失，当前仅覆盖 {covered} 级")
        return tuple(sorted(self.levels[level].items()))

    def describe(self) -> str:
        covered = ", ".join(str(item) for item in sorted(self.levels))
        return (
            f"等级表：{covered} 级 | 来源 {self.source or '未注明'} | "
            f"版本 {self.game_version} | 可信度 {self.data_confidence}"
        )


def load_odds_table(path: str | Path | None = None) -> OddsTable:
    """读取并校验等级费用概率表。"""
    table_path = Path(path) if path is not None else DEFAULT_ODDS_PATH
    if not table_path.exists():
        raise ValueError(f"等级费用概率表不存在：{table_path}")
    try:
        raw = json.loads(table_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"等级费用概率表不是合法 JSON：{table_path}（{exc}）") from exc
    return parse_odds_table(raw)


def parse_odds_table(raw: dict[str, Any]) -> OddsTable:
    if not isinstance(raw, dict):
        raise ValueError("等级费用概率表的内容必须为 JSON 对象")
    cost_buckets = raw.get("cost_buckets", list(EXPECTED_COST_BUCKETS))
    if tuple(cost_buckets) != EXPECTED_COST_BUCKETS:
        raise ValueError(f"cost_buckets 必须为 {list(EXPECTED_COST_BUCKETS)}，当前为 {cost_buckets!r}")

    rows = raw.get("levels")
    if not isinstance(rows, list) or not rows:
        raise ValueError("等级费用概率表必须包含非空的 levels 数组")

    levels: dict[int, dict[int, float]] = {}
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("levels 中的每一项都必须为对象")
        level = require_int("level", row.get("level"), 1, 10)
        if level in levels:
            raise ValueError(f"等级 {level} 重复出现")
        odds_raw = row.get("odds")
        if not isinstance(odds_raw, dict):
            raise ValueError(f"等级 {level} 的 odds 必须为对象")
        odds: dict[int, float] = {}
        for cost in EXPECTED_COST_BUCKETS:
            key = str(cost)
            if key not in odds_raw:
                raise ValueError(f"等级 {level} 缺少 {cost} 费的概率")
            odds[cost] = require_probability(f"odds[{level}][{cost}]", odds_raw[key])
        levels[level] = odds

    return OddsTable(
        levels=levels,
        source=str(raw.get("source", "")),
        game_version=str(raw.get("game_version", "unverified")),
        data_confidence=str(raw.get("data_confidence", "assumption")),
        retrieved_at=str(raw.get("retrieved_at", "")),
    )
