"""引擎包：商店生成、蒙特卡洛、精确解与统计。"""

from .champion_pool import (
    PoolSingleGameResult,
    draw_shop_targets,
    simulate_single_game_pool,
)
from .hit_rate import HitRateEstimate, estimate_hit_probability
from .pool_simulator import (
    POOL_ASSUMPTIONS,
    run_pool_simulation,
    simulate_budget_pool,
)
from .probability import (
    MAX_EXACT_BUDGET,
    binomial_pmf,
    exact_budget_curve,
    exact_success_probability,
)
from .shop import FixedProbabilityShop, Shop
from .simulator import (
    ASSUMPTIONS,
    DEFAULT_CHUNK_SIZE,
    SingleGameResult,
    run_simulation,
    simulate_budget,
    simulate_single_game,
)
from .statistics import Z_95, success_rate, wilson_interval

__all__ = [
    "ASSUMPTIONS",
    "DEFAULT_CHUNK_SIZE",
    "FixedProbabilityShop",
    "HitRateEstimate",
    "MAX_EXACT_BUDGET",
    "POOL_ASSUMPTIONS",
    "PoolSingleGameResult",
    "Shop",
    "SingleGameResult",
    "Z_95",
    "binomial_pmf",
    "draw_shop_targets",
    "estimate_hit_probability",
    "exact_budget_curve",
    "exact_success_probability",
    "run_pool_simulation",
    "run_simulation",
    "simulate_budget",
    "simulate_budget_pool",
    "simulate_single_game",
    "simulate_single_game_pool",
    "success_rate",
    "wilson_interval",
]
