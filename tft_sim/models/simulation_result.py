"""模拟请求与结果对象（仅模式 B：动态卡池）。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .game_config import GameConfig, require_int


@dataclass(frozen=True)
class SimulationRequest:
    """一次模式 B 模拟的完整输入。"""

    level: int
    gold: int
    owned: int
    champion_cost: int
    simulations: int
    config: GameConfig = field(default_factory=GameConfig)
    seed: int | None = None
    others_owned: int = 0

    def __post_init__(self) -> None:
        validate_request(self)

    @property
    def need(self) -> int:
        """距离三星还需要的张数（已持有 9 张时为 0）。"""
        return max(0, self.config.three_star_count - self.owned)

    def describe(self) -> str:
        return (
            f"等级 {self.level} | 金币 {self.gold} | 已持有 {self.owned}/"
            f"{self.config.three_star_count} | {self.champion_cost} 费 | "
            f"池模型 | 其他玩家持有 {self.others_owned} | "
            f"模拟 {self.simulations} 次"
        )


def validate_request(request: SimulationRequest) -> None:
    """逐项校验请求参数；不满足时抛出 ValueError（消息包含字段名）。"""
    config = request.config
    require_int("level", request.level, config.min_level, config.max_level)
    require_int("gold", request.gold, 0)
    require_int("owned", request.owned, 0, config.three_star_count)
    require_int("champion_cost", request.champion_cost, 1, 5)
    require_int("simulations", request.simulations, 1)
    require_int("shop_size", config.shop_size, 1)
    require_int("refresh_cost", config.refresh_cost, 1)
    require_int("others_owned", request.others_owned, 0)
    if request.seed is not None:
        require_int("seed", request.seed, 0)


@dataclass(frozen=True)
class SimulationResult:
    """单个金币预算下的模式 B 模拟结果。"""

    budget: int
    requested_simulations: int
    simulations: int
    successes: int
    failures: int
    success_rate: float
    confidence_interval: tuple[float, float]
    elapsed_seconds: float
    cancelled: bool = False
    model: str = "pool"
    assumptions: tuple[str, ...] = ()

    @property
    def confidence_level(self) -> float:
        return 0.95


@dataclass(frozen=True)
class SimulationReport:
    """一次运行（可含多个预算档位）的汇总结果。"""

    request: SimulationRequest
    results: tuple[SimulationResult, ...]
    total_elapsed_seconds: float
    model: str = "pool"
    data_confidence: str = "assumption"
    cancelled: bool = False

    def to_dict(self) -> dict[str, Any]:
        """转为可序列化字典，供 JSON 导出或写入 SQLite。"""
        from dataclasses import asdict

        payload = asdict(self)
        for result in payload["results"]:
            result["confidence_interval"] = list(result["confidence_interval"])
            result["assumptions"] = list(result["assumptions"])
        return payload
