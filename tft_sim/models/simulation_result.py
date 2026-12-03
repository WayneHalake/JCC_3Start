"""模拟请求与结果对象。字段设计兼顾 CLI 输出与后续 SQLite 历史记录。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .game_config import GameConfig, require_int, require_probability


@dataclass(frozen=True)
class SimulationRequest:
    """一次模拟的完整输入。

    构造时即完成校验，非法参数会抛出带字段名的 ValueError，
    GUI / CLI 可以直接把消息展示给用户。
    """

    level: int
    gold: int
    owned: int
    champion_cost: int
    hit_probability: float
    simulations: int
    config: GameConfig = field(default_factory=GameConfig)
    seed: int | None = None
    mode: str = "fixed"
    others_owned: int = 0

    def __post_init__(self) -> None:
        validate_request(self)
        # 统一为 float，避免整数 1 与 1.0 在序列化时不一致。
        object.__setattr__(self, "hit_probability", float(self.hit_probability))

    @property
    def need(self) -> int:
        """距离三星还需要的张数（已持有 9 张时为 0）。"""
        return max(0, self.config.three_star_count - self.owned)

    def describe(self) -> str:
        if self.mode == "pool":
            return (
                f"等级 {self.level} | 金币 {self.gold} | 已持有 {self.owned}/"
                f"{self.config.three_star_count} | {self.champion_cost} 费 | "
                f"池模型 | 其他玩家持有 {self.others_owned} | 模拟 {self.simulations} 次"
            )
        return (
            f"等级 {self.level} | 金币 {self.gold} | 已持有 {self.owned}/"
            f"{self.config.three_star_count} | {self.champion_cost} 费 | "
            f"单格命中率 {self.hit_probability:.2%} | 模拟 {self.simulations} 次"
        )


def validate_request(request: SimulationRequest) -> None:
    """逐项校验请求参数；不满足时抛出 ValueError（消息包含字段名）。"""
    config = request.config
    require_int("level", request.level, config.min_level, config.max_level)
    require_int("gold", request.gold, 0)
    require_int("owned", request.owned, 0, config.three_star_count)
    require_int("champion_cost", request.champion_cost, 1, 5)
    require_probability("hit_probability", request.hit_probability)
    require_int("simulations", request.simulations, 1)
    require_int("shop_size", config.shop_size, 1)
    require_int("refresh_cost", config.refresh_cost, 1)
    if request.mode not in ("fixed", "pool"):
        raise ValueError(f"mode 必须是 'fixed' 或 'pool'，当前为 {request.mode!r}")
    require_int("others_owned", request.others_owned, 0)
    if request.seed is not None:
        require_int("seed", request.seed, 0)


@dataclass(frozen=True)
class SimulationResult:
    """单个金币预算下的模拟结果。"""

    budget: int
    requested_simulations: int
    simulations: int
    successes: int
    failures: int
    success_rate: float
    confidence_interval: tuple[float, float]
    elapsed_seconds: float
    exact_rate: float | None = None
    cancelled: bool = False
    model: str = "fixed_probability"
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
    model: str = "fixed_probability"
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
