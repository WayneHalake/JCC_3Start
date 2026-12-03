# 金铲铲追三星概率模拟器（V1 · 引擎层）

计算「在给定金币预算下，持续刷新商店追出三星」的成功率。支持两种模式：**模式 A：固定命中概率**（含精确解对照）与**模式 B：动态卡池**（按等级费用表 + 卡池剩余抽样）。当前为命令行版本，**暂无 GUI**。

> ⚠️ 这是简化概率模型，不是金铲铲真实抽卡机制的还原。结果只在 `docs/rules-and-assumptions.md` 列出的假设下成立。

## 当前状态

| 模块 | 状态 |
| --- | --- |
| 模式 A 模拟引擎（NumPy 分块向量化、可取消） | ✅ |
| 等级费用概率表 → 单格命中率推算（可选） | ✅ |
| 卡池规模数据（1–5 费英雄数/每英雄副本数） | ✅ |
| 精确解（动态规划）与理论对照 | ✅ |
| 金币预算对比、Wilson 95% 置信区间 | ✅ |
| 命令行入口 + JSON 配置 | ✅ |
| 测试（模式 A 边界 + 模式 B 卡池/一致性） | ✅ |
| 模式 B：动态卡池（V1.1，含同费卡池/卖出策略） | ✅ |
| GUI（PySide6） | ⏳ 暂缓 |
| 历史记录（SQLite） | ⏳ 暂缓 |

## 安装与运行

```bash
python -m pip install numpy pytest

# 默认参数：8 级、50 金币、已持有 5 张、4 费、单格命中率 0.35、10 万次模拟
python main.py

# 自定义参数，并对比 10/20/30/40/50 金币预算
python main.py --level 8 --gold 50 --owned 5 --cost 4 \
               --hit-probability 0.35 --simulations 100000 \
               --budgets 10,20,30,40,50 --exact

# 使用配置文件
python main.py --config data/game_config.json

# 用等级表推算命中率：8 级 4 费 20% × 1/10 = 2%
python main.py --level-odds --level 8 --cost 4 --champions-of-cost 10 \
               --owned 7 --budgets 20,30,40,50

# 也可以直接给出目标棋子占该费用池的比例
python main.py --level-odds --level 8 --cost 4 --target-share 0.1 --owned 7

# 模式 B：动态卡池（8 级 4 费、已持有 7 张、其他玩家持有 0 张）
python main.py --mode pool --level 8 --cost 4 --owned 7 --gold 30 \
               --others-owned 0 --budgets 20,30,40,50

# 关闭同费卡池策略，只看目标棋子
python main.py --mode pool --level 8 --cost 4 --owned 7 --gold 30 --no-buy-same-cost

# 固定随机种子，结果可复现
python main.py --seed 42
```

运行测试：

```bash
python -m pytest tests/ -v
```

## 命令行参数

| 参数 | 默认 | 说明 |
| --- | --- | --- |
| `--mode` | fixed | fixed=模式 A（固定命中率），pool=模式 B（动态卡池） |
| `--level` | 8 | 玩家等级（2–9） |
| `--gold` | 50 | 单次模拟的初始金币 |
| `--owned` | 5 | 已持有目标棋子（0–9） |
| `--others-owned` | 0 | 其他玩家持有的目标棋子数量（仅模式 B） |
| `--no-buy-same-cost` | 关 | 关闭同费买入；默认会在目标未出现时买同费其他英雄 |
| `--bench-limit` | 8 | 同费其他棋子的手牌上限（仅模式 B） |
| `--max-copies-per-champion` | 2 | 同一同费英雄最多持有的张数（仅模式 B） |
| `--cost` | 4 | 目标棋子费用（1–5） |
| `--hit-probability` | 0.35 | 模式 A 单格命中概率（0–1），**假设值** |
| `--level-odds` | 关 | 用等级费用表推算单格命中率（替代 `--hit-probability`） |
| `--target-share` | 无 | 目标棋子占该费用池的比例（0–1），需配合 `--level-odds` |
| `--champions-of-cost` | 无 | 该费用棋子种类数，按 `1/N` 均匀估算占比，需配合 `--level-odds` |
| `--odds-table` | `data/odds_by_level.json` | 等级费用概率表路径 |
| `--pool-table` | `data/champion_pool.json` | 卡池数据路径（仅模式 B） |
| `--simulations` | 100000 | 每档预算的模拟次数 |
| `--budgets` | 空 | 逗号分隔的预算档位；为空时只跑 `--gold` |
| `--shop-size` | 5 | 每次商店格子数 |
| `--refresh-cost` | 2 | 每次刷新费用 |
| `--no-purchase-cost` | 关 | 购买棋子不扣金币（纯刷新模型） |
| `--exact` | 关 | 同时输出精确解（模式 A）；模式 B 会忽略 |
| `--seed` | 随机 | 随机种子 |
| `--config` | 无 | 读取 JSON 配置，命令行参数优先 |
| `--check-config` | 关 | 只校验配置与卡池/等级表数据，然后退出 |

## 配置项与游戏更新流程

游戏数据都放在 `data/` 下，代码不写死数值：

| 文件 | 内容 | 更新时注意 |
| --- | --- | --- |
| `data/game_config.json` | 模型参数、数据文件路径、版本号 | `pool_table_path` / `odds_table_path` 相对**配置文件所在目录** |
| `data/champion_pool.json` | 1–5 费英雄数、每英雄卡数 | `total_copies = champion_count × copies_per_champion`；`total_copies_all` 为合计 |
| `data/odds_by_level.json` | 2–9 级单格费用概率 | 每级 5 个值，必须和为 1 |

等级费用表已由用户确认可信（`data_confidence: official`）；卡池数据仍为 `assumption`，用户表示可能有些出入。

更新游戏数据后建议按顺序执行：

```bash
# 1. 修改上面的 JSON
# 2. 校验路径、格式、概率和、卡池总量
python main.py --check-config

# 3. 再运行模拟
python main.py --mode pool --level 8 --cost 4 --owned 7 --gold 30
```

如果要做多套赛季配置，可以复制 `data/` 为一套目录：

```text
data/seasons/s1/
├── game_config.json   # 其中 pool_table_path: "champion_pool.json"
├── champion_pool.json
└── odds_by_level.json

python main.py --config data/seasons/s1/game_config.json --check-config
```

路径会相对 `game_config.json` 所在目录解析，不需要改代码。

## 输出说明

- **成功率 / 失败率**：成功局数占比；
- **95% 置信区间**：Wilson 区间，只反映抽样误差；
- **精确解**：同一口径下的理论值，用于判断模拟是否收敛（模式 B 不提供）；
- **模式 B**：报告头部会显示卡池规模、等级表与目标初始剩余；
- **耗时**：本档预算的墙钟时间。

结果中会明确标注模型类型与假设清单，避免被误读为真实游戏概率。

## 目录

```text
main.py                 命令行入口
tft_sim/                引擎（models / engine / cli）
data/game_config.json   可配置默认值（假设数据）
data/odds_by_level.json 2–9 级费用概率（用户提供，未核实；模式 A 可选用）
data/champion_pool.json 1–5 费英雄数/每英雄副本数（用户提供，未核实；模式 B 使用）
docs/PRD.md             产品需求原文
docs/design.md          技术设计
docs/rules-and-assumptions.md  规则口径与可信度
docs/test-plan.md       测试计划与验收映射
docs/todo.md            后续开发清单（优先级、验收、风险）
tests/                  pytest 用例
```

## 后续

完整待办、优先级、验收标准与待决问题见 [`docs/todo.md`](docs/todo.md)。

近期重点：

1. 核实模式 B 的商店锁定/返还、出售、升级等规则（见 `docs/rules-and-assumptions.md` §6.3）；
2. 引擎收尾：JSON 输出、精确解曲线导出；
3. 接入 PySide6 + SQLite 历史记录。
