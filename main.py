"""命令行入口。

用法示例：
    python main.py
    python main.py --owned 7 --gold 40 --hit-probability 0.3 --simulations 100000
    python main.py --budgets 10,20,30,40,50 --exact --seed 42
"""

from __future__ import annotations

from tft_sim.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
