# 技术设计说明（V1 引擎层）

> 对应 PRD：`docs/PRD.md`。本文把 PRD 的产品语言翻译成可执行的技术契约。
> **当前范围：模式 A（固定命中概率）与模式 B（动态卡池，V1 简化规则）的模拟引擎、模式 A 精确解对照、命令行入口与测试；不含 GUI、不含数据库。**

## 1. 范围与边界

| 项 | V1 本阶段 | 说明 |
| --- | --- | --- |
| 模式 A：固定命中概率 | ✅ 实现 | 每格独立伯努利，命中概率可配置 |
| 模式 B：动态卡池 | ✅ V1.1 | 含同费卡池/卖出策略；商店锁定、他人持牌等按简化口径，见 `docs/rules-and-assumptions.md` §6.3 |
| 金币预算对比 | ✅ 实现 | 每个预算独立跑一遍模拟 |
| 95% 置信区间 | ✅ 实现 | Wilson 区间 |
| 精确解对照 | ✅ 模式 A | 用动态规划算理论值；模式 B 状态空间过大，不提供精确解 |
| 模拟取消 / 进度回调 | ✅ 引擎层支持 | GUI 后续直接接 QThread 信号 |
| 历史记录（SQLite） | ⏸ 暂缓 | 结果对象已设计为可序列化，便于落库 |
| GUI | ⏸ 暂缓 | 按用户决定 |

## 2. 目录结构与依赖方向

```text
JCC_3Start/
├── main.py                      # 命令行入口（python main.py ...）
├── tft_sim/
│   ├── __init__.py
│   ├── models/
│   │   ├── game_config.py       # GameConfig：可配置的游戏/模型参数 + 校验
│   │   ├── odds_table.py        # 等级-费用概率表加载与校验
│   │   ├── pool_table.py        # 卡池规模表加载与校验
│   │   └── simulation_result.py # 请求、单预算结果、汇总结果
│   ├── engine/
│   │   ├── shop.py              # 商店生成（模式 A：独立伯努利）
│   │   ├── simulator.py         # 模式 A：单局 + 蒙特卡洛
│   │   ├── champion_pool.py     # 模式 B：卡池抽样 + 单局
│   │   ├── pool_simulator.py    # 模式 B：批量蒙特卡洛
│   │   ├── probability.py       # 精确解 DP（模式 A）
│   │   ├── hit_rate.py          # 等级表 → 目标棋子单格命中率
│   │   └── statistics.py        # 成功率、Wilson 置信区间
│   └── cli.py                   # 参数解析、输出格式化
├── data/
│   ├── game_config.json         # 默认参数与元数据（不写死代码）
│   ├── odds_by_level.json       # 2-9 级费用概率（用户提供，未核实；模式 A 可选用）
│   └── champion_pool.json       # 1-5 费英雄数/每英雄副本数（用户提供，未核实）
├── docs/
│   ├── PRD.md
│   ├── design.md                # 本文件
│   ├── rules-and-assumptions.md # 规则口径与数据可信度
│   ├── test-plan.md             # 测试用例 ↔ PRD 验收映射
│   └── todo.md                  # 后续开发清单（优先级/验收/风险）
└── tests/
    ├── conftest.py
    ├── test_config.py
    ├── test_shop.py
    ├── test_simulator.py
    ├── test_probability.py
    ├── test_statistics.py
    ├── test_odds_table.py
    ├── test_hit_rate.py
    ├── test_champion_pool.py
    ├── test_pool_simulator.py
    └── test_cli.py
```

依赖方向严格单向：`cli → engine → models`，`models` 不依赖任何引擎模块。这样后续接 GUI 时，界面层只依赖 `engine`/`models`，不需要改动核心。

## 3. 数据模型

### 3.1 `GameConfig`（可配置项，不写死）

| 字段 | 类型 | 默认值 | 校验 |
| --- | --- | --- | --- |
| `three_star_count` | int | 9 | == 9（V1 固定，来自 PRD；如赛季变化需改配置） |
| `shop_size` | int | 5 | ≥ 1 |
| `refresh_cost` | int | 2 | ≥ 1（0 会让刷新无成本，模拟没有终止条件） |
| `champion_cost` | int | 4 | 1..5 |
| `pool_table_path` | str | `champion_pool.json` | 非空；相对配置文件所在目录 |
| `odds_table_path` | str | `odds_by_level.json` | 非空；相对配置文件所在目录 |
| `purchase_costs_gold` | bool | true | 购买目标棋子是否扣金币，见 §5.2 |
| `simulation_default` | int | 100000 | > 0 |
| `min_level` | int | 2 | ≥ 1；默认 2 |
| `max_level` | int | 9 | ≥ `min_level`；默认 9 |
| `game_version` | str | `"demo"` | — |
| `data_confidence` | str | `"assumption"` | `official` / `user_input` / `assumption` |

`GameConfig.from_json(path)` 读取 `data/game_config.json`；文件缺失时回落到内置默认值并给出警告，不静默改口径。

### 3.2 `SimulationRequest`

```python
@dataclass(frozen=True)
class SimulationRequest:
    level: int
    gold: int
    owned: int
    champion_cost: int
    hit_probability: float          # 模式 A：单格命中概率
    config: GameConfig
    simulations: int
    seed: int | None = None         # 固定种子用于复现
```

校验在构造前由 `validate_request()` 统一完成，错误以 `ValueError` 抛出，CLI 转为可读中文提示。

### 3.3 `SimulationResult`

```python
@dataclass(frozen=True)
class SimulationResult:
    budget: int
    requested_simulations: int                # 请求的模拟次数
    simulations: int                          # 实际完成次数（取消时小于请求值）
    successes: int
    failures: int
    success_rate: float
    confidence_interval: tuple[float, float]   # Wilson 95%
    elapsed_seconds: float
    exact_rate: float | None                   # 精确解，可选
    cancelled: bool = False
    model: str = "fixed_probability"
    assumptions: tuple[str, ...]               # 明确标注简化假设
```

汇总对象 `SimulationReport` 持有 `results: list[SimulationResult]`、`request`、`total_elapsed_seconds`，可直接 `dataclasses.asdict()` 后写 SQLite/JSON。

### 3.4 等级-费用概率表（模式 A 可选用，模式 B 预留）

文件：`data/odds_by_level.json`。字段：

| 字段 | 说明 |
| --- | --- |
| `data_confidence` | `official`（用户 2026-12-03 确认可信；赛季版本待补） |
| `source` / `retrieved_at` | 数据来源与录入日期 |
| `game_version` | `unverified`，待确认赛季/版本 |
| `cost_buckets` | 费用列表 `[1, 2, 3, 4, 5]` |
| `levels` | 每项 `{level, odds}`，`odds` 的键为费用字符串，值为 0–1 概率 |

覆盖 **2–9 级**；1 级与 10 级不支持。模式 A 可通过 `--level-odds` 读取该文件，
按 §4.5 的公式推算单格命中率；模式 B 已使用本文件按等级查表。
每级概率之和为 1，由 `tests/test_odds_table.py` 校验。

### 3.5 卡池规模表（模式 B）

文件：`data/champion_pool.json`。

| 字段 | 说明 |
| --- | --- |
| `data_confidence` | `assumption`，核实前不得改为 `official` |
| `costs` | 每项 `{cost, champion_count, copies_per_champion, total_copies}` |
| `total_copies_all` | 全池总张数，当前 2086 |

| 费用 | 英雄数 | 每英雄副本数 | 总张数 |
| ---: | ---: | ---: | ---: |
| 1 | 29 | 30 | 870 |
| 2 | 22 | 25 | 550 |
| 3 | 22 | 18 | 396 |
| 4 | 18 | 10 | 180 |
| 5 | 10 | 9 | 90 |

目标棋子按该费用中的一个英雄处理（已确认）：初始剩余 = `copies_per_champion - owned - others_owned`；
同费用其他英雄剩余 = `(champion_count - 1) × copies_per_champion`。
模式 A 不读取此文件；模式 B 的 `ChampionPool` / `PoolTable` 使用。

## 4. 核心算法

### 4.1 单局流程（模式 A）

```text
初始化：remaining = 9 - owned；gold = budget
若 remaining <= 0：立即成功（不消耗金币）
循环：
  若 gold < refresh_cost：失败，结束
  gold -= refresh_cost
  生成 shop_size 个格子，每格命中 ~ Bernoulli(p)，得到 hits
  可购买数 m = min(hits, remaining)
  若 purchase_costs_gold：
      m = min(m, gold // champion_cost)
      gold -= m * champion_cost
  remaining -= m
  若 remaining == 0：成功，结束
  轮数达到 gold 允许的上限（budget // refresh_cost）也必然结束
```

每局的状态（`gold`、`remaining`）全部是局部变量，卡池/随机数由调用方按局隔离，满足 PRD「不同模拟局之间不能污染」。

### 4.2 蒙特卡洛：分块 + 向量化 + 可取消

纯 Python 逐局循环在 100 万次时不可接受。实现方式：

- 用 NumPy 一次性并行维护 `chunk_size`（默认 100_000）条独立对局的状态数组；
- 每轮刷新：`hits = rng.binomial(shop_size, p, size=alive_count)`，批量扣费、扣牌、判定成功；
- 已结束的对局从活跃集合中移除，循环上限为 `budget // refresh_cost`（有限）；
- 每完成一个 chunk 调用一次 `progress_callback(done, total)`，并检查 `cancel_event`；取消时返回已完成部分的统计并置 `cancelled=True`，不抛异常。

这样单次 100 万模拟在普通机器上为秒级，且 GUI 线程不会被长时间占死。

### 4.3 精确解（理论对照）

模式 A 的状态空间很小（`remaining ∈ 1..9`，`gold ∈ 0..budget`），可以对「成功概率」做精确动态规划：

```text
f(remaining, gold):
    若 remaining <= 0: 1
    若 gold < refresh_cost: 0
    g = gold - refresh_cost
    m_max = min(remaining, g // champion_cost)   # 若购买扣费
    f = Σ_{k=0..shop_size} Binom(k; shop_size, p) * f(remaining - min(k, m_max), g - min(k, m_max)*champion_cost)
```

用记忆化/自底向上实现，复杂度 `O(9 × budget × shop_size)`，预算 1000 金币也只需毫秒级。

**用途**：
1. 测试中与蒙特卡洛结果比对（容差按 Wilson 区间宽度设定），验证模拟器无偏；
2. CLI `--exact` 直接输出理论值，用户可判断模拟是否收敛；
3. 后续做「预算-成功率曲线」时可用精确解替代高次数模拟，节省算力。

注意：精确解与模拟器必须共用同一套口径（是否扣买牌费、是否允许同店重复命中），否则对照没有意义。测试会同时覆盖两种口径。

### 4.4 统计

- 成功率 `p̂ = successes / simulations`；
- 95% 置信区间用 **Wilson score interval**（成功率接近 0/1 时仍有效，避免正态近似的越界）：

```text
center = (p̂ + z²/2n) / (1 + z²/n)
half   = z/(1 + z²/n) * sqrt(p̂(1-p̂)/n + z²/(4n²))
```

`z = 1.959963984540054`。当 `n = 0` 时区间为 `(0, 0)` 并由校验层阻止。

### 4.5 等级表 → 单格命中率（`engine/hit_rate.py`）

启用 `--level-odds` 时，CLI 不再使用 `--hit-probability`，而是按等级表推算：

```text
p = P(等级 → 该费用) × 目标棋子占该费用池的比例
```

- 等级费用概率来自 `data/odds_by_level.json` 的**单格**口径；
- 占比两种来源：`--target-share`（直接给）或 `--champions-of-cost N`（按 `1/N` 均匀）；
- 两者互斥，必须提供其一；等级缺失（当前 1、10 级）直接报错；
- 估算过程（含公式展开）打印在报告头部的「命中率推算」行，便于追溯；
- 这仍属于模式 A：不建模卡池剩余，均匀假设只是简化。

示例：8 级 4 费 20% × 1/10 = 2.000%。

### 4.6 模式 B：动态卡池（`engine/champion_pool.py`、`engine/pool_simulator.py`）

单局流程：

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
      买同费其他英雄：同一英雄最多持有 2 张、同费手牌 ≤ 8、金币允许
      held[i] += n；other_remaining[i] -= n
  need == 0 -> 成功
  target_remaining == 0 -> 失败（目标已被抽空）
```

- 商店内的 `target_temp` / `other_temp` 是临时副本，未购买不写回；只有买下的 `m` 从真实池扣除。
- 同一商店允许出现多张同一英雄，直到其剩余耗尽（已确认）。
- 每局独立初始化池；批量版本用 NumPy 分块向量化，5 个格子逐格推进。
- V1 不实现出售与升级；已确认规则：出售直接返还卡池，升级不改变已刷新商店、只影响后续刷新。
- 不提供精确解：完整卡池 + 等级概率的状态空间过大。
- 口径与假设见 `docs/rules-and-assumptions.md` §6.3。

## 5. 关键口径决策

### 5.1 「当前金币」与预算的含义

- `gold` 是**本次模拟可投入的金币总量**，已包含刷新费与买牌费；
- 预算对比中的每个档位视为**独立的初始金币**，从同一 `owned` 出发重新模拟；不是「在 50 金币基础上再追加 20」。

### 5.2 模式 A 是否扣买牌费

PRD 4.1 有「目标棋子费用」，4.3 第 7 步要求「更新金币和棋子数量」，但 4.2 模式 A 的参数表只列了刷新费。两种读法都会改变结果，因此：

- **默认 `purchase_costs_gold = true`**：买 1 张扣 `champion_cost` 金币，金币不够则买不起，剩余命中作废（商店不保留）；
- 可配置为 `false`，得到「只扣刷新费」的纯刷新模型，便于与二项分布做最简单的理论对照；
- 两种口径都会在测试中与精确解交叉验证，并写入结果对象的 `assumptions`。

### 5.3 同店重复命中

模式 A 明确假设：5 个格子**相互独立**，同一商店可以出现多张目标棋子，不受「卡池剩余」限制。这是简化模型，不是真实游戏机制；任何展示都必须带「简化模型」标注。

模式 B 同样允许同店出现多张同一英雄，但按卡池剩余张数无放回抽取；该规则已由用户确认（2026-12-03）。

### 5.4 已持有 9 张

`remaining <= 0` 时直接返回成功率 1.0、耗时 0，不进入模拟循环，也不扣金币。

## 6. 错误处理与校验

`validate_request()` 覆盖：

| 参数 | 规则 | 错误提示 |
| --- | --- | --- |
| `level` | `min_level`..`max_level`（默认 2–9） | 等级需在 2–9 之间 |
| `gold` | ≥ 0 的整数 | 金币不能为负数 |
| `owned` | 0..9 | 已持有数量需在 0–9 之间 |
| `champion_cost` | 1..5 的整数 | 棋子费用需为 1–5 |
| `hit_probability` | 0.0..1.0 | 单格命中概率需在 0–1 之间 |
| `simulations` | > 0 的整数 | 模拟次数必须大于 0 |
| `shop_size` | ≥ 1 | 商店格子数至少为 1 |
| `refresh_cost` | ≥ 1 | 刷新费用必须为正（0 会让刷新无成本） |
| `target_share` | (0, 1] | 目标棋子占比必须大于 0 且不超过 1 |
| `champions_of_cost` | ≥ 1 的整数 | 该费用棋子种类数至少为 1 |
| `--level-odds` 的等级 | 必须在概率表中 | 该等级概率缺失（当前仅 2–9 级） |
| `mode` | `fixed` / `pool` | 模式只能是 fixed 或 pool |
| `others_owned` | ≥ 0 的整数 | 其他玩家持有数量不能为负 |
| 池校验 | `owned + others_owned ≤ copies_per_champion` | 目标棋子持有总数超过卡池 |
| 预算列表 | 非空、每项 ≥ 0 | 金币预算需为非负整数 |

布尔入参不接受 `0/1` 之外的隐式转换；浮点概率为 `nan`/`inf` 时直接拒绝。

## 7. 性能与可扩展性

- 单预算 100 万次：NumPy 分块向量化，秒级；`chunk_size` 可调以控制内存；
- 多预算：顺序执行，每个预算复用同一 RNG 但用不同流（`SeedSequence.spawn`），避免档位间相关性；
- 取消：`threading.Event`，引擎不依赖 Qt，后续 GUI 用 `QThread` + 信号桥接即可；
- 模式 B 使用独立的 `champion_pool.py` / `pool_simulator.py`，不改变模式 A 的 `Shop` 协议与模拟器；
- 后续可把池抽样抽象成 `Shop` 协议的实现，供 GUI 或新策略复用。

## 8. 已知限制

1. 模式 A 不建模卡池、其他玩家持牌；等级费用概率仅用于命中率估算（见 §4.5）；
2. 模式 B 的商店锁定/返还仍为简化默认；出售同费棋子（原价返还、返还卡池）已实现；出售其他费用棋子、升级仍不实现；同一商店可重复出现同一英雄已确认（见 `rules-and-assumptions.md` §6.3），结果仍需标注「简化规则」；
3. 模式 B 不建模其他玩家持有非目标棋子，其他英雄按满额处理；
4. 不建模利息、连胜、升级、经验、妮蔻、装备等运营行为（PRD 4.3 明确排除）；
5. 精确解仅用于模式 A，假设每轮命中数服从 `Binomial(shop_size, p)` 且各轮独立；模式 B 不提供精确解；
6. 结果仅代表「按给定假设持续刷新并购买」的成功率，不代表真实对局胜率；
7. 未实现历史记录与 GUI，`SimulationReport` 的字段已按 PRD 4.5 预留；
8. 精确解最多支持 200,000 金币预算；超出时 `--exact` 不再输出理论值，但模拟不受影响。
