import json

import pytest

from tft_sim.models.game_config import (
    GameConfig,
    load_config,
    require_int,
    require_probability,
)


def test_defaults_are_documented_assumptions():
    config = GameConfig()
    assert config.three_star_count == 9
    assert config.shop_size == 5
    assert config.refresh_cost == 2
    assert config.champion_cost == 4
    assert config.purchase_costs_gold is True
    assert config.simulation_default == 100_000
    assert config.min_level == 2
    assert config.max_level == 9
    assert config.data_confidence == "assumption"


def test_project_config_json_loads():
    config = load_config()
    assert config.game_version == "demo"
    assert config.data_confidence == "assumption"
    assert config.notes  # 至少有一条「假设数据」说明


def test_load_from_file(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(
        json.dumps({"shop_size": 6, "refresh_cost": 3, "notes": ["测试配置"]}),
        encoding="utf-8",
    )
    config = load_config(path)
    assert config.shop_size == 6
    assert config.refresh_cost == 3
    assert config.notes == ("测试配置",)
    # 未指定的字段保持默认值
    assert config.champion_cost == 4


def test_missing_file_falls_back_with_warning(tmp_path):
    with pytest.warns(UserWarning, match="配置文件不存在"):
        config = load_config(tmp_path / "missing.json")
    assert config == GameConfig()


def test_invalid_json_rejected(tmp_path):
    path = tmp_path / "broken.json"
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(ValueError, match="JSON"):
        load_config(path)


def test_unknown_keys_warn(tmp_path):
    path = tmp_path / "extra.json"
    path.write_text(json.dumps({"shop_size": 5, "mystery": 1}), encoding="utf-8")
    with pytest.warns(UserWarning, match="未知配置项"):
        config = load_config(path)
    assert config.shop_size == 5


@pytest.mark.parametrize(
    "kwargs, field",
    [
        ({"shop_size": 0}, "shop_size"),
        ({"refresh_cost": 0}, "refresh_cost"),
        ({"three_star_count": 0}, "three_star_count"),
        ({"champion_cost": 6}, "champion_cost"),
        ({"purchase_costs_gold": 1}, "purchase_costs_gold"),
        ({"data_confidence": "guess"}, "data_confidence"),
        ({"min_level": 5, "max_level": 3}, "max_level"),
    ],
)
def test_invalid_config_rejected(kwargs, field):
    with pytest.raises(ValueError, match=field):
        GameConfig(**kwargs)


def test_data_file_paths_are_configurable():
    config = load_config()
    assert config.pool_table_path == "champion_pool.json"
    assert config.odds_table_path == "odds_by_level.json"


def test_empty_data_file_paths_rejected():
    with pytest.raises(ValueError, match="pool_table_path"):
        GameConfig(pool_table_path="")
    with pytest.raises(ValueError, match="odds_table_path"):
        GameConfig(odds_table_path="")


def test_to_dict_roundtrip():
    config = GameConfig(shop_size=6, notes=("a", "b"))
    assert GameConfig.from_dict(config.to_dict()) == config


def test_require_int_rejects_bool_and_float():
    with pytest.raises(ValueError, match="flag"):
        require_int("flag", True, 0)
    with pytest.raises(ValueError, match="count"):
        require_int("count", 1.5, 0)
    with pytest.raises(ValueError, match="count"):
        require_int("count", 3, 0, 2)


def test_require_probability_rejects_nan_and_inf():
    for value in (float("nan"), float("inf"), -0.1, 1.1):
        with pytest.raises(ValueError, match="probability"):
            require_probability("probability", value)
    assert require_probability("probability", 1) == 1.0
