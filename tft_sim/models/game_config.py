"""游戏与模型参数，以及基础校验工具。

所有默认值都是「演示/假设数据」，不代表任何具体赛季的官方数据。
数值可通过 data/game_config.json 覆盖，不在代码中写死。
"""

from __future__ import annotations

import json
import math
import warnings
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any, Iterable

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_PATH = _PROJECT_ROOT / "data" / "game_config.json"

ALLOWED_DATA_CONFIDENCE = ("official", "user_input", "assumption")


def require_int(name: str, value: Any, minimum: int, maximum: int | None = None) -> int:
    """校验整数参数（bool 不算整数），失败时抛出带字段名的 ValueError。"""
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} 必须为整数，当前为 {value!r}")
    if value < minimum:
        raise ValueError(f"{name} 不能小于 {minimum}，当前为 {value}")
    if maximum is not None and value > maximum:
        raise ValueError(f"{name} 不能大于 {maximum}，当前为 {value}")
    return value


def require_probability(name: str, value: Any) -> float:
    """校验概率参数，拒绝 nan / inf / 越界值。"""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} 必须为数字，当前为 {value!r}")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{name} 必须是有限数值，当前为 {value!r}")
    if number < 0.0 or number > 1.0:
        raise ValueError(f"{name} 需在 0 到 1 之间，当前为 {value!r}")
    return number


@dataclass(frozen=True)
class GameConfig:
    """游戏规则与模型参数。

    purchase_costs_gold=True 时，每购买一张目标棋子扣除 champion_cost 金币；
    设为 False 得到「只扣刷新费」的纯刷新模型。
    """

    game_version: str = "demo"
    data_confidence: str = "assumption"
    pool_table_path: str = "champion_pool.json"
    odds_table_path: str = "odds_by_level.json"
    three_star_count: int = 9
    shop_size: int = 5
    refresh_cost: int = 2
    champion_cost: int = 4
    purchase_costs_gold: bool = True
    simulation_default: int = 100_000
    min_level: int = 2
    max_level: int = 9
    notes: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.notes, tuple):
            object.__setattr__(self, "notes", tuple(self.notes))
        self.validate()

    def validate(self) -> None:
        if not isinstance(self.game_version, str) or not self.game_version:
            raise ValueError("game_version 必须为非空字符串")
        if self.data_confidence not in ALLOWED_DATA_CONFIDENCE:
            raise ValueError(
                f"data_confidence 必须是 {ALLOWED_DATA_CONFIDENCE} 之一，"
                f"当前为 {self.data_confidence!r}"
            )
        if not isinstance(self.pool_table_path, str) or not self.pool_table_path:
            raise ValueError("pool_table_path 必须为非空字符串")
        if not isinstance(self.odds_table_path, str) or not self.odds_table_path:
            raise ValueError("odds_table_path 必须为非空字符串")
        require_int("three_star_count", self.three_star_count, 1)
        require_int("shop_size", self.shop_size, 1)
        # refresh_cost 必须为正，否则「刷新」可无限进行，模拟没有确定终止条件。
        require_int("refresh_cost", self.refresh_cost, 1)
        require_int("champion_cost", self.champion_cost, 1, 5)
        require_int("simulation_default", self.simulation_default, 1)
        require_int("min_level", self.min_level, 1)
        require_int("max_level", self.max_level, self.min_level)
        if not isinstance(self.purchase_costs_gold, bool):
            raise ValueError("purchase_costs_gold 必须为布尔值")
        for note in self.notes:
            if not isinstance(note, str):
                raise ValueError("notes 中的每一项都必须为字符串")

    @classmethod
    def from_dict(cls, data: dict[str, Any], *, ignore_unknown: bool = True) -> "GameConfig":
        if not isinstance(data, dict):
            raise ValueError("配置内容必须为 JSON 对象")
        known = {field.name for field in fields(cls)}
        unknown = set(data) - known
        if unknown and not ignore_unknown:
            raise ValueError(f"未知配置项：{', '.join(sorted(unknown))}")
        if unknown:
            warnings.warn(
                f"忽略未知配置项：{', '.join(sorted(unknown))}",
                stacklevel=2,
            )
        kwargs = {key: value for key, value in data.items() if key in known}
        if "notes" in kwargs and not isinstance(kwargs["notes"], (list, tuple)):
            raise ValueError("notes 必须为字符串数组")
        return cls(**kwargs)

    def to_dict(self) -> dict[str, Any]:
        return {
            field.name: (list(getattr(self, field.name)) if field.name == "notes" else getattr(self, field.name))
            for field in fields(self)
        }

    def describe(self) -> str:
        purchase = "买牌扣金币" if self.purchase_costs_gold else "仅扣刷新费"
        return (
            f"{self.game_version} | 三星 {self.three_star_count} 张 | "
            f"商店 {self.shop_size} 格 | 刷新 {self.refresh_cost} 金币 | "
            f"{purchase} | 数据可信度 {self.data_confidence}"
        )


def load_config(path: str | Path | None = None) -> GameConfig:
    """从 JSON 加载配置；文件缺失时回落到默认值并发出警告。"""
    config_path = Path(path) if path is not None else DEFAULT_CONFIG_PATH
    if not config_path.exists():
        warnings.warn(f"配置文件不存在，使用内置默认值：{config_path}", stacklevel=2)
        return GameConfig()
    try:
        raw = json.loads(config_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"配置文件不是合法 JSON：{config_path}（{exc}）") from exc
    return GameConfig.from_dict(raw)
