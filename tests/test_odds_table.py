"""校验 data/odds_by_level.json 与用户提供的原始表一致，且概率结构合法。

该表属于模式 B 数据，模式 A 不读取；测试只保证数据录入正确、标注可信度。
"""

import json
from pathlib import Path

import pytest

DATA_PATH = Path(__file__).resolve().parents[1] / "data" / "odds_by_level.json"

# 用户提供的原始百分比表，逐项对照，防止录入时抄错。
SUPPLIED_PERCENT = {
    2: (100, 0, 0, 0, 0),
    3: (75, 25, 0, 0, 0),
    4: (55, 30, 15, 0, 0),
    5: (45, 33, 20, 2, 0),
    6: (35, 35, 25, 5, 0),
    7: (22, 35, 30, 12, 1),
    8: (15, 25, 35, 20, 5),
    9: (10, 15, 30, 30, 15),
}


@pytest.fixture(scope="module")
def table() -> dict:
    return json.loads(DATA_PATH.read_text(encoding="utf-8"))


def test_file_exists():
    assert DATA_PATH.is_file()


def test_levels_are_exactly_two_to_nine(table):
    assert [row["level"] for row in table["levels"]] == list(range(2, 10))


def test_cost_buckets_are_one_to_five(table):
    assert table["cost_buckets"] == [1, 2, 3, 4, 5]


def test_each_level_matches_supplied_table(table):
    for row in table["levels"]:
        expected = [value / 100.0 for value in SUPPLIED_PERCENT[row["level"]]]
        actual = [row["odds"][str(cost)] for cost in table["cost_buckets"]]
        assert actual == pytest.approx(expected, abs=1e-12)


def test_each_level_sums_to_one(table):
    for row in table["levels"]:
        assert sum(row["odds"].values()) == pytest.approx(1.0, abs=1e-12)


def test_odds_are_probabilities(table):
    for row in table["levels"]:
        assert set(row["odds"]) == {"1", "2", "3", "4", "5"}
        assert all(0.0 <= value <= 1.0 for value in row["odds"].values())


def test_metadata_marks_data_as_official(table):
    assert table["data_confidence"] == "official"
    assert table["game_version"] == "unverified"
    assert "确认" in table["source"]
    joined_notes = " ".join(table["notes"])
    assert "2-9 级" in joined_notes
    assert "模式 B" in joined_notes
