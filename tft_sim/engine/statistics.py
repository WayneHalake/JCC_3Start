"""统计工具：成功率与 Wilson 置信区间。"""

from __future__ import annotations

import math

# 95% 双侧置信水平对应的标准正态分位数。
Z_95 = 1.959963984540054


def success_rate(successes: int, trials: int) -> float:
    if trials <= 0:
        return 0.0
    if successes < 0 or successes > trials:
        raise ValueError(f"成功次数 {successes} 超出有效范围 0..{trials}")
    return successes / trials


def wilson_interval(successes: int, trials: int, z: float = Z_95) -> tuple[float, float]:
    """Wilson score 区间。

    相比正态近似，它在成功率接近 0 或 1 时仍保持在 [0, 1] 内，
    不会给出宽度为 0 或越界的区间。
    """
    if trials <= 0:
        return (0.0, 0.0)
    if successes < 0 or successes > trials:
        raise ValueError(f"成功次数 {successes} 超出有效范围 0..{trials}")
    if not math.isfinite(z) or z <= 0:
        raise ValueError(f"z 必须为正的有限数值，当前为 {z!r}")

    p = successes / trials
    denominator = 1.0 + z * z / trials
    center = (p + z * z / (2.0 * trials)) / denominator
    half = z * math.sqrt(p * (1.0 - p) / trials + z * z / (4.0 * trials * trials)) / denominator
    # 浮点误差可能让边界比点估计更靠外/更靠内一点点，显式把点估计包进区间。
    lower = min(max(0.0, center - half), p)
    upper = max(min(1.0, center + half), p)
    return (lower, upper)
