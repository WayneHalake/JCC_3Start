import math

import numpy as np
import pytest

from tft_sim.engine.shop import FixedProbabilityShop


def test_empirical_hit_rate_matches_probability():
    shop = FixedProbabilityShop(shop_size=5, hit_probability=0.3)
    draws = shop.draw_many(np.random.default_rng(1), 200_000)
    # 每个商店的命中张数 X ~ Binomial(5, 0.3)，均值 1.5。
    sigma = math.sqrt(5 * 0.3 * 0.7 / 200_000)
    assert abs(draws.mean() - 1.5) < 4 * sigma
    assert draws.min() >= 0
    assert draws.max() <= 5


def test_zero_probability_never_hits():
    shop = FixedProbabilityShop(5, 0.0)
    draws = shop.draw_many(np.random.default_rng(2), 5_000)
    assert (draws == 0).all()


def test_full_probability_always_fills_shop():
    shop = FixedProbabilityShop(5, 1.0)
    assert shop.draw(np.random.default_rng(3)) == 5
    assert (shop.draw_many(np.random.default_rng(4), 100) == 5).all()


def test_same_shop_can_contain_multiple_targets():
    shop = FixedProbabilityShop(5, 1.0)
    # 固定概率模型允许同一商店重复出现目标棋子（简化假设）。
    assert shop.draw(np.random.default_rng(5)) >= 2


def test_draw_returns_int_in_range():
    shop = FixedProbabilityShop(5, 0.5)
    rng = np.random.default_rng(6)
    for _ in range(200):
        value = shop.draw(rng)
        assert isinstance(value, int)
        assert 0 <= value <= 5


@pytest.mark.parametrize(
    "size, probability, field",
    [(0, 0.5, "shop_size"), (-1, 0.5, "shop_size"), (5, -0.1, "hit_probability"), (5, 1.1, "hit_probability")],
)
def test_invalid_shop_rejected(size, probability, field):
    with pytest.raises(ValueError, match=field):
        FixedProbabilityShop(size, probability)
