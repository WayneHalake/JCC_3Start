"""金铲铲追三星概率模拟器 —— 模式 B（动态卡池）。

对外入口：
    GameConfig / SimulationRequest / PoolStrategy
    run_pool_simulation / simulate_budget_pool
    simulate_single_game_pool / draw_shop
    load_pool_table / load_odds_table
"""

from __future__ import annotations

from .models.game_config import DEFAULT_CONFIG_PATH, GameConfig, load_config
from .models.odds_table import DEFAULT_ODDS_PATH, OddsTable, load_odds_table
from .models.pool_table import (
    DEFAULT_POOL_PATH,
    CostPool,
    PoolTable,
    load_pool_table,
)
from .models.simulation_result import (
    SimulationReport,
    SimulationRequest,
    SimulationResult,
    validate_request,
)
from .engine.champion_pool import (
    PoolSingleGameResult,
    PoolStrategy,
    ShopDraw,
    draw_shop,
    draw_shop_targets,
    simulate_single_game_pool,
)
from .engine.pool_simulator import (
    POOL_ASSUMPTIONS,
    run_pool_simulation,
    simulate_budget_pool,
)
from .engine.statistics import Z_95, success_rate, wilson_interval

__all__ = [
    "DEFAULT_CONFIG_PATH",
    "DEFAULT_ODDS_PATH",
    "DEFAULT_POOL_PATH",
    "CostPool",
    "GameConfig",
    "OddsTable",
    "POOL_ASSUMPTIONS",
    "PoolSingleGameResult",
    "PoolStrategy",
    "PoolTable",
    "ShopDraw",
    "SimulationReport",
    "SimulationRequest",
    "SimulationResult",
    "Z_95",
    "draw_shop",
    "draw_shop_targets",
    "load_config",
    "load_odds_table",
    "load_pool_table",
    "run_pool_simulation",
    "simulate_budget_pool",
    "simulate_single_game_pool",
    "success_rate",
    "validate_request",
    "wilson_interval",
]
