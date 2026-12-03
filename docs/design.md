# 技术设计说明（模式 B · 动态卡池）

> 对应 PRD：`docs/PRD.md`。本文把产品语言翻译成可执行的技术契约。
> **当前范围：模式 B 的卡池模拟、同费策略、命令行入口与测试；不含 GUI、不含数据库。**
> 模式 A（固定命中概率）已于 2026-12-03 移除，git 基线 `cab5a52` 可回滚。

## 1. 范围与边界

| 项 | 状态 | 说明 |
| --- | --- | --- |
| 模式 B：动态卡池 | ✅ V1.1 | 逐英雄卡池、同费买入/卖出、每英雄 2 张、手牌 8 格 |
| 金币预算对比 | ✅ | 每个预算独立跑一遍模拟 |
| Wilson 95% 置信区间 | ✅ | 只反映抽样误差 |
| 模拟取消 / 进度回调 | ✅ | `threading.Event` + 回调，供 CLI/GUI 使用 |
| 精确解对照 | ❌ | 模式 B 状态空间过大，只做蒙特卡洛 |
| 历史记录（SQLite） | ⏸ 暂缓 | 结果对象可序列化 |
| GUI | ⏸ 暂缓 | 按用户决定 |

## 2. 目录结构与依赖方向

```text
JCC_3Start/
├── main.py                      # 命令行入口
├── tft_sim/
│   ├── models/
│   │   ├── game_config.py       # GameConfig + 校验
│   │   ├── odds_table.py        # 等级-费用概率表
│   │   ├── pool_table.py        # 卡池规模表
│   │   └── simulation_result.py # 请求、结果、汇总
│   ├── engine/
│   │   ├── champion_pool.py     # 商店抽样 + 单局
│   │   ├── pool_simulator.py    # 批量蒙特卡洛
│   │   └── statistics.py        # 成功率、Wilson 区间
│   └── cli.py                   # 参数解析、输出格式化
├── data/
│   ├── game_config.json         # 模型参数 + 数据路径 + 版本
│   ├── odds_by_level.json       # 2–9 级单格费用概率
│   └── champion_pool.json       # 1–5 费英雄数/每英雄副本数
├── docs/
│   ├── PRD.md
│   ├── design.md
│   ├── rules-and-assumptions.md
│   ├── test-plan.md
│   └── todo.md
└── tests/
    ├── conftest.py
    ├── test_config.py
    ├── test_statistics.py
    ├── test_odds_table.py
    ├── test_champion_pool.py
    ├── test_pool_simulator.py
    └── test_cli.py
```

依赖方向：`cli → engine → models`，`models` 不依赖引擎。

## 3. 数据模型

### 3.1 `GameConfig`

| 字段 | 类型 | 默认值 | 校验 |
| --- | --- | --- | --- |
| `game_version` | str | `"demo"` | 非空 |
| `data_confidence` | str | `"assumption"` | `official` / `user_input` / `assumption` |
| `pool_table_path` | str | `champion_pool.json` | 非空；相对配置文件目录 |
| `odds_table_path` | str | `odds_by_level.json` | 非空；相对配置文件目录 |
| `three_star_count` | int | 9 | ≥ 1 |
| `shop_size` | int | 5 | ≥ 1 |
| `refresh_cost` | int | 2 | ≥ 1 |
| `champion_cost` | int | 4 | 1..5 |
| `purchase_costs_gold` | bool | true | 买牌是否扣金币 |
| `simulation_default` | int | 100000 | > 0 |
| `min_level` | int | 2 | ≥ 1 |
| `max_level` | int | 9 | ≥ `min_level` |
| `notes` | tuple[str, ...] | `()` | 字符串 |

### 3.2 `SimulationRequest`

```python
@dataclass(frozen=True)
class SimulationRequest:
    level: int
    gold: int
    owned: int
    champion_cost: int
    simulations: int
    config: GameConfig = field(default_factory=GameConfig)
    seed: int | None = None
    others_owned: int = 0
```

`need = max(0, three_star_count - owned)`。

### 3.3 `SimulationResult` / `SimulationReport`

```python
@dataclass(frozen=True)
class SimulationResult:
    budget: int
    requested_simulations: int
    simulations: int                  # 取消时小于请求值
    successes: int
    failures: int
    success_rate: float
    confidence_interval: tuple[float, float]  # Wilson 95%
    elapsed_seconds: float
    cancelled: bool = False
    model: str = "pool"
    assumptions: tuple[str, ...] = ()
```

`SimulationReport` 持有 `request`、`results`、`total_elapsed_seconds`、`model`、`data_confidence`、`cancelled`，可 `to_dict()` 后写 JSON/SQLite。

### 3.4 `PoolTable` / `CostPool`

文件 `data/champion_pool.json`：

```json
{
  "costs": [
    {"cost": 4, "champion_count": 18, "copies_per_champion": 10, "total_copies": 180}
  ],
  "total_copies_all": 2086
}
```

- `target_initial_remaining(owned, others_owned) = copies_per_champion - owned - others_owned`，不足时报错；
- `other_initial_remaining() = (champion_count - 1) × copies_per_champion`；
- 加载时校验 `total_copies` 与乘积一致、`total_copies_all` 与合计一致。

### 3.5 `OddsTable`

文件 `data/odds_by_level.json`：

| 字段 | 说明 |
| --- | --- |
| `data_confidence` | `official`（用户确认；版本待补） |
| `levels` | 每项 `{level, odds}`，`odds` 键为费用字符串，值为 0–1 |
| `cost_buckets` | `[1, 2, 3, 4, 5]` |

覆盖 2–9 级；每级概率和为 1。

## 4. 核心算法

### 4.1 单局流程

```text
need = 9 - owned
target_remaining = copies_per_champion - owned - others_owned
other_remaining = [copies_per_champion] × (champion_count - 1)
held = [0] × (champion_count - 1)
循环：
  金币不足刷新 -> 卖出同费棋子，直到够刷新（原价返还，返还卡池）
  仍不足刷新 -> 失败
  扣刷新费
  对 shop_size 个格子：
      按等级表单格概率抽费用
      若抽到目标费用：
          按各英雄剩余张数加权抽一个具体英雄
          目标 -> target_temp -= 1；其他英雄 i -> other_temp[i] -= 1
  若目标出现：
      买目标 m = min(hits, need, gold // champion_cost)
      金币不足 -> 卖出同费棋子凑钱
      target_remaining -= m；need -= m
  否则（目标未出现）：
      买同费其他英雄：同一英雄最多 2 张、同费手牌 ≤ 8、金币允许
      held[i] += n；other_remaining[i] -= n
  need == 0 -> 成功
  target_remaining == 0 -> 失败（目标已被抽空）
```

商店内的 `target_temp` / `other_temp` 是临时副本；未购买不写回，只有买下的棋子从真实池扣除。

### 4.2 批量向量化

- 每批 `chunk_size` 条对局，维护 `target[n]`、`other[n, K]`、`held[n, K]`、`bench[n]`、`gold[n]`、`need[n]`；
- 每格按等级表抽费用，对目标费用格子按 `[target, other...]` 权重抽英雄；
- 卖出按英雄顺序向量化：`ceil(need_gold / cost)` 张，直到够刷新/购买；
- 买同费逐英雄向量化：`min(商店命中, 2 - held, 8 - bench, gold // cost)`；
- 每轮检查取消标志并汇报进度。

### 4.3 购买/卖出策略

- 目标优先；只有目标未出现才买同费；
- 同费每个英雄最多持有 2 张，总手牌 8 张（目标不占）；
- 缺钱时按英雄顺序卖出同费棋子，原价返还金币并返还卡池；
- 目标棋子不卖；不买其他费用棋子。

### 4.4 统计

- `p̂ = successes / simulations`；
- Wilson 95% 区间，`z = 1.959963984540054`；
- `n = 0` 时区间为 `(0, 0)`。

## 5. 配置与数据更新

`GameConfig` 从 `data/game_config.json` 加载；`pool_table_path` / `odds_table_path` 相对配置文件所在目录解析。支持 `--config <season>/game_config.json` 指向一整套赛季数据。

`--check-config` 加载三份文件并校验：路径、JSON 格式、每级概率和、卡池总量、版本一致性。

## 6. 错误处理与校验

| 参数 | 规则 | 错误提示 |
| --- | --- | --- |
| `level` | 2..9 | 等级需在 2–9 之间 |
| `gold` | ≥ 0 的整数 | 金币不能为负数 |
| `owned` | 0..9 | 已持有数量需在 0–9 之间 |
| `champion_cost` | 1..5 | 棋子费用需为 1–5 |
| `simulations` | > 0 | 模拟次数必须大于 0 |
| `shop_size` | ≥ 1 | 商店格子数至少为 1 |
| `refresh_cost` | ≥ 1 | 刷新费用必须为正 |
| `others_owned` | ≥ 0 | 其他玩家持有数量不能为负 |
| `bench_limit` | ≥ 1 | 手牌上限至少为 1 |
| `max_copies_per_champion` | 1..`bench_limit` | 每英雄上限需在 1..手牌上限之间 |
| 池校验 | `owned + others_owned ≤ copies_per_champion` | 目标棋子持有总数超过卡池 |
| 预算列表 | 非空、每项 ≥ 0 | 金币预算需为非负整数 |

## 7. 性能

- 模式 B 批量：5 万次/档、4 费 18 英雄约 0.75–1.9 秒；1 费 29 英雄约 2–3 秒/10 万；
- 内存：`chunk_size × 英雄数` 的整型数组，默认 chunk 10 万；
- 取消：`threading.Event`；进度：`progress_callback(done, total)`；
- 多预算顺序执行，每个预算独立随机流。

## 8. 已知限制

1. 卡池数据标为 `assumption`，用户表示可能有出入；等级表 `official` 但版本未核实。
2. 商店锁定/返还、出售其他费用、升级、妮蔻/复制器、选秀、海克斯等未建模。
3. 其他玩家只扣目标棋子，其他英雄按满额处理。
4. 只买目标与同费其他英雄，不买其他费用，不卖目标。
5. 不提供精确解，结果只有蒙特卡洛估计与置信区间。
6. 结果代表「只靠金币刷新购买」的保守下限，不代表真实对局胜率。

## 9. 已移除的模式 A

模式 A 的固定概率商店、蒙特卡洛、精确解 DP、等级表命中率推算及相关测试已于 2026-12-03 移除。删除前版本见 git 提交 `cab5a52`。
