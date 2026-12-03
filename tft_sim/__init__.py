"""金铲铲追三星概率模拟器 —— V1 引擎层（模式 A：固定命中概率）。

对外入口：
    GameConfig          游戏与模型参数（可从 JSON 加载）
    SimulationRequest   一次模拟的输入
    run_simulation      多预算蒙特卡洛
    simulate_budget     单预算蒙特卡洛
    simulate_single_game 单局模拟（用于校验语义）
    exact_success_probability 理论精确解（模式 A）
"""

from __future__ import annotations

from .models.game_config import DEFAULT_CONFIG_PATH, GameConfig, load_config
from .models.odds_table import DEFAULT_ODDS_PATH, OddsTable, load_odds_table
from .models.simulation_result import (
    SimulationReport,
    SimulationRequest,
    SimulationResult,
    validate_request,
)
from .engine.hit_rate import HitRateEstimate, estimate_hit_probability
from .engine.probability import exact_success_probability
from .engine.simulator import (
    ASSUMPTIONS,
    SingleGameResult,
    run_simulation,
    simulate_budget,
    simulate_single_game,
)
from .engine.statistics import wilson_interval

__all__ = [
    "ASSUMPTIONS",
    "DEFAULT_CONFIG_PATH",
    "DEFAULT_ODDS_PATH",
    "GameConfig",
    "HitRateEstimate",
    "OddsTable",
    "SimulationReport",
    "SimulationRequest",
    "SimulationResult",
    "SingleGameResult",
    "estimate_hit_probability",
    "exact_success_probability",
    "load_config",
    "load_odds_table",
    "run_simulation",
    "simulate_budget",
    "simulate_single_game",
    "validate_request",
    "wilson_interval",
]
