"""校验 data/champion_pool.json：英雄数、每英雄副本数与总张数。

数据口径：29/22/22/18/10 是英雄个数，30/25/18/10/9 是每个英雄的副本数。
"""

import json
from pathlib import Path

import pytest

from tft_sim.models.pool_table import (
    CostPool,
    load_pool_table,
    parse_pool_table,
)

DATA_PATH = Path(__file__).resolve().parents[1] / "data" / "champion_pool.json"

# cost -> (英雄数, 每英雄副本数, 该费用总张数)
SUPPLIED = {
    1: (29, 30, 870),
    2: (22, 25, 550),
    3: (22, 18, 396),
    4: (18, 10, 180),
    5: (10, 9, 90),
}
TOTAL_COPIES = 2086


@pytest.fixture(scope="module")
def table():
    return load_pool_table()


def test_file_exists():
    assert DATA_PATH.is_file()


def test_costs_match_supplied_data(table):
    for cost, (champions, copies, total) in SUPPLIED.items():
        pool = table.for_cost(cost)
        assert pool.champion_count == champions
        assert pool.copies_per_champion == copies
        assert pool.total_copies == total


def test_total_copies(table):
    assert table.total_copies == TOTAL_COPIES
    assert sum(pool.total_copies for pool in table.costs.values()) == TOTAL_COPIES


def test_target_initial_remaining(table):
    four_cost = table.for_cost(4)
    assert four_cost.target_initial_remaining(owned=5, others_owned=0) == 5
    assert four_cost.target_initial_remaining(owned=8, others_owned=2) == 0


def test_target_remaining_cannot_be_negative(table):
    with pytest.raises(ValueError, match="超过卡池"):
        table.for_cost(4).target_initial_remaining(owned=8, others_owned=3)


def test_other_champions_are_full(table):
    assert table.for_cost(4).other_initial_remaining() == 17 * 10
    assert table.for_cost(5).other_initial_remaining() == 9 * 9


def test_metadata_marks_data_as_unverified(table):
    assert table.data_confidence == "assumption"
    assert table.game_version == "unverified"
    assert table.source


def test_json_declares_matching_totals():
    raw = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    assert raw["total_copies_all"] == TOTAL_COPIES
    for row in raw["costs"]:
        assert row["total_copies"] == row["champion_count"] * row["copies_per_champion"]


def _valid_rows() -> list[dict]:
    return [
        {"cost": cost, "champion_count": champions, "copies_per_champion": copies}
        for cost, (champions, copies, _total) in SUPPLIED.items()
    ]


def test_parse_rejects_inconsistent_total():
    rows = _valid_rows()
    rows[0]["total_copies"] = 1
    with pytest.raises(ValueError, match="total_copies"):
        parse_pool_table({"costs": rows})


def test_parse_rejects_missing_cost():
    with pytest.raises(ValueError, match="覆盖"):
        parse_pool_table({"costs": _valid_rows()[:4]})


def test_parse_rejects_duplicate_cost():
    rows = _valid_rows()
    rows.append(rows[0])
    with pytest.raises(ValueError, match="重复"):
        parse_pool_table({"costs": rows})


@pytest.mark.parametrize(
    "cost, champions, copies",
    [(0, 10, 10), (6, 10, 10), (4, 0, 10), (4, 10, 0)],
)
def test_cost_pool_rejects_invalid_values(cost, champions, copies):
    with pytest.raises(ValueError):
        CostPool(cost=cost, champion_count=champions, copies_per_champion=copies)
