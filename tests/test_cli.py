import json
import shutil
from pathlib import Path

import pytest

from tft_sim.cli import (
    check_data_versions,
    format_report,
    main,
    parse_budgets,
)
from tft_sim.engine.simulator import run_simulation
from tft_sim.models.game_config import GameConfig
from tft_sim.models.odds_table import OddsTable
from tft_sim.models.pool_table import CostPool, PoolTable
from tft_sim.models.simulation_result import SimulationRequest


def test_parse_budgets():
    assert parse_budgets("10, 20 ,30") == [10, 20, 30]
    assert parse_budgets("10,10") == [10, 10]
    assert parse_budgets("") is None
    assert parse_budgets(None) is None
    with pytest.raises(ValueError, match="整数"):
        parse_budgets("10,abc")


def test_format_report_marks_simplified_model():
    request = SimulationRequest(
        level=8,
        gold=10,
        owned=5,
        champion_cost=4,
        hit_probability=0.3,
        simulations=1_000,
        seed=1,
    )
    report = run_simulation(request, budgets=[10, 20], include_exact=True)
    text = format_report(report, include_exact=True)
    assert "简化模型" in text
    assert "95% 置信区间" in text
    assert "精确解" in text
    assert "不代表真实对局概率" in text
    assert "数据可信度：assumption" in text


def test_main_rejects_invalid_parameters(capsys):
    assert main(["--owned", "10"]) == 2
    captured = capsys.readouterr()
    assert "owned" in captured.err


def test_main_runs_end_to_end(capsys):
    assert main(["--simulations", "1_000", "--budgets", "10,20", "--seed", "1"]) == 0
    captured = capsys.readouterr()
    assert "成功率" in captured.out
    assert "模式 A" in captured.out


def test_main_accepts_exact_and_no_purchase_cost(capsys):
    assert (
        main(
            [
                "--simulations",
                "1_000",
                "--budgets",
                "10,20",
                "--exact",
                "--no-purchase-cost",
                "--seed",
                "1",
            ]
        )
        == 0
    )
    captured = capsys.readouterr()
    assert "仅扣刷新费" in captured.out


def test_level_odds_estimates_hit_probability(capsys):
    code = main(
        [
            "--level-odds",
            "--level",
            "8",
            "--cost",
            "4",
            "--champions-of-cost",
            "10",
            "--simulations",
            "1_000",
            "--budgets",
            "20",
            "--seed",
            "1",
        ]
    )
    assert code == 0
    captured = capsys.readouterr()
    assert "命中率推算" in captured.out
    assert "2.000%" in captured.out


def test_level_odds_requires_share_or_champions(capsys):
    assert main(["--level-odds", "--simulations", "1_000"]) == 2
    assert "target-share" in capsys.readouterr().err


def test_share_without_level_odds_rejected(capsys):
    assert main(["--target-share", "0.1", "--simulations", "1_000"]) == 2
    assert "level-odds" in capsys.readouterr().err


def test_check_config_default(capsys):
    assert main(["--check-config"]) == 0
    out = capsys.readouterr().out
    assert "配置校验" in out
    assert "合计 2086 张" in out
    assert "校验通过" in out


def test_check_config_resolves_paths_relative_to_config(tmp_path, capsys):
    project = Path(__file__).resolve().parents[1]
    shutil.copy(project / "data" / "champion_pool.json", tmp_path / "pool.json")
    shutil.copy(project / "data" / "odds_by_level.json", tmp_path / "odds.json")
    config_path = tmp_path / "game_config.json"
    config_path.write_text(
        json.dumps(
            {
                "game_version": "test-season",
                "data_confidence": "assumption",
                "pool_table_path": "pool.json",
                "odds_table_path": "odds.json",
            }
        ),
        encoding="utf-8",
    )

    assert main(["--check-config", "--config", str(config_path)]) == 0
    out = capsys.readouterr().out
    assert "合计 2086 张" in out
    assert "test-season" in out


def test_check_data_versions_warns_unverified():
    warnings = check_data_versions(
        GameConfig(), _tiny_pool("unverified"), _tiny_odds("unverified")
    )
    assert warnings


def test_check_data_versions_rejects_mixed_known_versions():
    with pytest.raises(ValueError, match="不一致"):
        check_data_versions(
            GameConfig(game_version="season-a"),
            _tiny_pool("season-b"),
            _tiny_odds("season-b"),
        )


def _tiny_pool(version: str) -> PoolTable:
    return PoolTable(
        costs={cost: CostPool(cost, 1, 1) for cost in (1, 2, 3, 4, 5)},
        game_version=version,
    )


def _tiny_odds(version: str) -> OddsTable:
    return OddsTable(
        levels={2: {1: 1.0, 2: 0.0, 3: 0.0, 4: 0.0, 5: 0.0}},
        game_version=version,
    )
