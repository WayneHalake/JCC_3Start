"""命令行入口（模式 B：动态卡池）。

用法示例：
    python main.py
    python main.py --level 8 --cost 4 --owned 7 --gold 30
    python main.py --budgets 10,20,30,40,50 --seed 42
    python main.py --check-config
"""

from __future__ import annotations

from tft_sim.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
