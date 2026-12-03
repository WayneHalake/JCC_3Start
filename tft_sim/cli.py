"""命令行入口：模式 B（动态卡池）。

用法示例：
    python main.py
    python main.py --level 8 --cost 4 --owned 7 --gold 30
    python main.py --budgets 10,20,30,40,50
    python main.py --check-config
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import replace
from pathlib import Path
from typing import Sequence

from .engine.champion_pool import PoolStrategy
from .engine.pool_simulator import DEFAULT_CHUNK_SIZE, run_pool_simulation
from .models.game_config import DEFAULT_CONFIG_PATH, load_config
from .models.odds_table import load_odds_table
from .models.pool_table import load_pool_table
from .models.simulation_result import SimulationReport, SimulationRequest

MODEL_LABEL = "模式 B · 动态卡池（V1.1 同费策略）"


def parse_budgets(text: str | None) -> list[int] | None:
    """把 '10,20,30' 解析为 [10, 20, 30]；空串返回 None。"""
    if text is None or not text.strip():
        return None
    budgets: list[int] = []
    for part in text.split(","):
        piece = part.strip()
        if not piece:
            continue
        try:
            budgets.append(int(piece))
        except ValueError as exc:
            raise ValueError(f"金币预算必须为整数，收到 {piece!r}") from exc
    if not budgets:
        raise ValueError("金币预算列表不能为空")
    return budgets


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python main.py",
        description=(
            "金铲铲追三星概率模拟器（模式 B：动态卡池）。"
            "结果只在该简化模型与给定数据下成立。"
        ),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--config", type=str, default=None, help="JSON 配置文件路径")
    parser.add_argument(
        "--check-config",
        action="store_true",
        help="只校验配置文件与卡池/等级表数据，然后退出",
    )
    parser.add_argument("--level", type=int, default=8, help="玩家等级（2-9）")
    parser.add_argument("--gold", type=int, default=50, help="单次模拟的初始金币")
    parser.add_argument("--owned", type=int, default=5, help="已持有目标棋子数量（0-9）")
    parser.add_argument(
        "--others-owned",
        type=int,
        default=0,
        help="其他玩家持有的目标棋子数量",
    )
    parser.add_argument(
        "--no-buy-same-cost",
        dest="buy_same_cost",
        action="store_false",
        default=True,
        help="不购买同费用的其他英雄（默认会在目标未出现时买同费）",
    )
    parser.add_argument(
        "--bench-limit",
        type=int,
        default=8,
        help="同费其他棋子的手牌上限",
    )
    parser.add_argument(
        "--max-copies-per-champion",
        type=int,
        default=2,
        help="同一同费英雄最多持有的张数",
    )
    parser.add_argument("--cost", type=int, default=4, help="目标棋子费用（1-5）")
    parser.add_argument(
        "--simulations",
        type=int,
        default=None,
        help="每档预算的模拟次数（默认取配置文件 simulation_default）",
    )
    parser.add_argument(
        "--budgets",
        type=str,
        default=None,
        help="逗号分隔的金币预算档位，例如 10,20,30；为空时只跑 --gold",
    )
    parser.add_argument("--shop-size", type=int, default=None, help="每次商店格子数（覆盖配置）")
    parser.add_argument("--refresh-cost", type=int, default=None, help="每次刷新金币（覆盖配置）")
    parser.add_argument(
        "--no-purchase-cost",
        dest="purchase_costs_gold",
        action="store_false",
        default=None,
        help="购买棋子不扣金币（纯刷新模型；会关闭同费买入）",
    )
    parser.add_argument(
        "--pool-table",
        type=str,
        default=None,
        help="卡池数据 JSON 路径（默认 data/champion_pool.json）",
    )
    parser.add_argument(
        "--odds-table",
        type=str,
        default=None,
        help="等级费用概率表 JSON 路径（默认 data/odds_by_level.json）",
    )
    parser.add_argument("--seed", type=int, default=None, help="随机种子，便于复现")
    parser.add_argument(
        "--chunk-size",
        type=int,
        default=DEFAULT_CHUNK_SIZE,
        help="每批并行推进的模拟局数",
    )
    parser.add_argument("--progress", action="store_true", help="向 stderr 输出进度")
    return parser


class _ProgressPrinter:
    def __init__(self, enabled: bool) -> None:
        self.enabled = enabled
        self.last_percent = -1
        self.started = False

    def __call__(self, done: int, total: int) -> None:
        if not self.enabled or total <= 0:
            return
        percent = min(100, int(done * 100 / total))
        if percent == self.last_percent or (percent % 10 != 0 and percent != 100):
            return
        self.last_percent = percent
        self.started = True
        print(f"\r进度 {percent:3d}% ({done}/{total})", end="", file=sys.stderr, flush=True)

    def close(self) -> None:
        if self.started:
            print(file=sys.stderr)


def _format_interval(interval: tuple[float, float]) -> str:
    low, high = interval
    return f"[{low:.3%}, {high:.3%}]"


def check_data_versions(config, pool_table, odds_table) -> list[str]:
    """校验配置文件与两份数据文件的版本是否一致。"""
    versions = {
        "game_config": config.game_version,
        "champion_pool": pool_table.game_version,
        "odds_by_level": odds_table.game_version,
    }
    warnings: list[str] = []
    if any(value in ("", "unverified") for value in versions.values()):
        warnings.append(f"数据版本未核实：{versions}")
    known = {value for value in versions.values() if value not in ("", "unverified")}
    if len(known) > 1:
        raise ValueError(f"数据文件版本不一致，请统一 game_version：{versions}")
    return warnings


def format_config_report(config, pool_table, odds_table, warnings: Sequence[str]) -> str:
    lines = ["=" * 78, "配置校验", "=" * 78]
    lines.append(f"配置：{config.describe()}")
    lines.append(f"卡池路径：{config.pool_table_path}")
    lines.append(f"等级表路径：{config.odds_table_path}")
    lines.append(pool_table.describe())
    lines.append(odds_table.describe())
    for warning in warnings:
        lines.append(f"提示：{warning}")
    lines.append("校验通过。")
    lines.append("=" * 78)
    return "\n".join(lines)


def format_report(report: SimulationReport, *, extra_notes: Sequence[str] = ()) -> str:
    request = report.request
    lines: list[str] = []
    lines.append("=" * 78)
    lines.append("金铲铲追三星概率模拟器 · 模式 B")
    lines.append(f"模型：{MODEL_LABEL}")
    lines.append(f"数据可信度：{report.data_confidence}（简化规则，非真实游戏数值）")
    lines.append("-" * 78)
    lines.append(f"输入：{request.describe()}")
    lines.append(f"配置：{request.config.describe()}")
    for note in extra_notes:
        lines.append(note)
    lines.append("-" * 78)

    header = (
        f"{'预算':>6}  {'模拟次数':>10}  {'成功':>9}  {'失败':>9}  "
        f"{'成功率':>8}  {'95% 置信区间':>22}  {'耗时':>8}"
    )
    lines.append(header)

    for result in report.results:
        lines.append(
            f"{result.budget:>6}  {result.simulations:>10,}  {result.successes:>9,}  "
            f"{result.failures:>9,}  {result.success_rate:>8.2%}  "
            f"{_format_interval(result.confidence_interval):>22}  "
            f"{result.elapsed_seconds:>7.3f}s"
        )

    lines.append("-" * 78)
    lines.append(f"总耗时：{report.total_elapsed_seconds:.3f}s")
    if report.cancelled:
        lines.append("状态：模拟已取消，以上为已完成部分的结果。")
    lines.append("提示：本结果只反映上述假设与输入，不代表真实对局概率。")
    lines.append("=" * 78)
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    progress = _ProgressPrinter(args.progress)
    notes: list[str] = []
    try:
        config = load_config(args.config)
        config_path = Path(args.config).resolve() if args.config else DEFAULT_CONFIG_PATH
        config_dir = config_path.parent

        overrides: dict[str, object] = {}
        if args.shop_size is not None:
            overrides["shop_size"] = args.shop_size
        if args.refresh_cost is not None:
            overrides["refresh_cost"] = args.refresh_cost
        if args.purchase_costs_gold is not None:
            overrides["purchase_costs_gold"] = args.purchase_costs_gold
        if overrides:
            config = replace(config, **overrides)

        simulations = (
            config.simulation_default if args.simulations is None else args.simulations
        )
        budgets = parse_budgets(args.budgets)
        pool_path = args.pool_table or (config_dir / config.pool_table_path)
        odds_path = args.odds_table or (config_dir / config.odds_table_path)

        if args.check_config:
            pool_table = load_pool_table(pool_path)
            odds_table = load_odds_table(odds_path)
            warnings = check_data_versions(config, pool_table, odds_table)
            print(format_config_report(config, pool_table, odds_table, warnings))
            return 0

        pool_table = load_pool_table(pool_path)
        odds_table = load_odds_table(odds_path)
        strategy = PoolStrategy(
            buy_same_cost=args.buy_same_cost,
            bench_limit=args.bench_limit,
            max_copies_per_champion=args.max_copies_per_champion,
        )

        request = SimulationRequest(
            level=args.level,
            gold=args.gold,
            owned=args.owned,
            champion_cost=args.cost,
            simulations=simulations,
            config=config,
            seed=args.seed,
            others_owned=args.others_owned,
        )

        notes.append(pool_table.describe())
        notes.append(odds_table.describe())
        if strategy.buy_same_cost and config.purchase_costs_gold:
            notes.append(
                f"同费策略：目标未出现时购买同费，每英雄最多 "
                f"{strategy.max_copies_per_champion} 张，手牌上限 "
                f"{strategy.bench_limit}，缺钱原价卖出"
            )
        elif not config.purchase_costs_gold:
            notes.append("买牌不扣金币：同费买入/卖出策略不触发")
        else:
            notes.append("同费策略：不购买同费其他英雄")

        if request.need > 0:
            cost_pool = pool_table.for_cost(args.cost)
            target_initial = cost_pool.target_initial_remaining(
                args.owned, args.others_owned
            )
            notes.append(
                f"目标棋子初始剩余：{args.cost} 费每英雄 "
                f"{cost_pool.copies_per_champion} 张 - 自己 {args.owned} "
                f"- 其他玩家 {args.others_owned} = {target_initial} 张；"
                f"同费用其他英雄 {cost_pool.other_initial_remaining()} 张"
            )

        report = run_pool_simulation(
            request,
            pool_table=pool_table,
            odds_table=odds_table,
            strategy=strategy,
            budgets=budgets,
            progress_callback=progress,
            chunk_size=args.chunk_size,
        )
    except ValueError as exc:
        progress.close()
        print(f"参数错误：{exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        progress.close()
        print("模拟已中断。", file=sys.stderr)
        return 130

    progress.close()
    print(format_report(report, extra_notes=notes))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
