import pytest

from tft_sim.engine.hit_rate import estimate_hit_probability
from tft_sim.models.odds_table import (
    DEFAULT_ODDS_PATH,
    load_odds_table,
    parse_odds_table,
)


@pytest.fixture(scope="module")
def table():
    return load_odds_table()


def test_default_table_is_loadable(table):
    assert DEFAULT_ODDS_PATH.is_file()
    assert table.levels[8][4] == pytest.approx(0.20)
    assert table.data_confidence == "official"


def test_cost_probability_lookup(table):
    assert table.cost_probability(8, 4) == pytest.approx(0.20)
    assert table.cost_probability(9, 5) == pytest.approx(0.15)
    assert table.cost_probability(2, 1) == pytest.approx(1.0)


def test_missing_level_rejected(table):
    for level in (1, 10):
        with pytest.raises(ValueError, match="等级"):
            table.cost_probability(level, 4)


def test_estimate_with_target_share(table):
    estimate = estimate_hit_probability(
        level=8, cost=4, odds_table=table, target_share=0.1
    )
    assert estimate.cost_probability == pytest.approx(0.20)
    assert estimate.target_share == pytest.approx(0.1)
    assert estimate.hit_probability == pytest.approx(0.02)
    assert estimate.basis == "target_share"
    assert "2.000%" in estimate.describe()


def test_estimate_with_champions_of_cost(table):
    estimate = estimate_hit_probability(
        level=8, cost=4, odds_table=table, champions_of_cost=10
    )
    assert estimate.hit_probability == pytest.approx(0.02)
    assert estimate.basis == "uniform_cost_pool"
    assert estimate.champions_of_cost == 10
    assert "均匀分布" in estimate.describe()


def test_estimate_matches_formula(table):
    estimate = estimate_hit_probability(
        level=9, cost=5, odds_table=table, target_share=0.125
    )
    assert estimate.hit_probability == pytest.approx(0.15 * 0.125)


def test_share_and_champions_are_exclusive(table):
    with pytest.raises(ValueError, match="只能提供其中一个"):
        estimate_hit_probability(
            level=8,
            cost=4,
            odds_table=table,
            target_share=0.1,
            champions_of_cost=10,
        )


def test_requires_share_or_champions(table):
    with pytest.raises(ValueError, match="target_share 或 champions_of_cost"):
        estimate_hit_probability(level=8, cost=4, odds_table=table)


@pytest.mark.parametrize("value", [0, -0.1, 1.1])
def test_invalid_target_share_rejected(table, value):
    with pytest.raises(ValueError, match="target_share"):
        estimate_hit_probability(
            level=8, cost=4, odds_table=table, target_share=value
        )


@pytest.mark.parametrize("value", [0, -1])
def test_invalid_champions_of_cost_rejected(table, value):
    with pytest.raises(ValueError, match="champions_of_cost"):
        estimate_hit_probability(
            level=8, cost=4, odds_table=table, champions_of_cost=value
        )


def test_missing_table_rejected(tmp_path):
    with pytest.raises(ValueError, match="不存在"):
        load_odds_table(tmp_path / "missing.json")


def test_probabilities_must_sum_to_one():
    raw = {
        "levels": [
            {
                "level": 8,
                "odds": {"1": 0.5, "2": 0.2, "3": 0.1, "4": 0.1, "5": 0.0},
            }
        ]
    }
    with pytest.raises(ValueError, match="概率之和"):
        parse_odds_table(raw)


def test_parse_rejects_duplicate_levels():
    row = {"level": 8, "odds": {"1": 0.2, "2": 0.2, "3": 0.2, "4": 0.2, "5": 0.2}}
    with pytest.raises(ValueError, match="重复"):
        parse_odds_table({"levels": [row, row]})
