"""模式 B 引擎包：卡池抽样、批量模拟与统计。"""

from .champion_pool import (
    PoolSingleGameResult,
    PoolStrategy,
    ShopDraw,
    draw_shop,
    draw_shop_targets,
    simulate_single_game_pool,
)
from .pool_simulator import (
    DEFAULT_CHUNK_SIZE,
    POOL_ASSUMPTIONS,
    run_pool_simulation,
    simulate_budget_pool,
)
from .statistics import Z_95, success_rate, wilson_interval

__all__ = [
    "DEFAULT_CHUNK_SIZE",
    "POOL_ASSUMPTIONS",
    "PoolSingleGameResult",
    "PoolStrategy",
    "ShopDraw",
    "Z_95",
    "draw_shop",
    "draw_shop_targets",
    "run_pool_simulation",
    "simulate_budget_pool",
    "simulate_single_game_pool",
    "success_rate",
    "wilson_interval",
]
