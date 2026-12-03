# 金铲铲追三星概率模拟器（模式 B · 动态卡池）

计算「在给定金币预算下，持续刷新商店追出三星」的成功率。当前只保留**模式 B：动态卡池**，包含同费卡池/卖出策略；暂无 GUI。

> 模式 A（固定命中概率）已于 2026-12-03 移除。git 基线提交 `cab5a52` 保留了移除前的完整版本，需要时可回滚。
>
> ⚠️ 这是简化模型，不是金铲铲真实抽卡机制的完整还原。结果只在 `docs/rules-and-assumptions.md` 列出的假设与数据下成立。

## 当前状态

| 模块 | 状态 |
| --- | --- |
| 模式 B 模拟引擎（逐英雄卡池、NumPy 分块向量化、可取消） | ✅ |
| 同费卡池策略（目标未出现时买同费、每英雄 2 张、手牌 8 格、缺钱原价卖出） | ✅ |
| 金币预算对比、Wilson 95% 置信区间 | ✅ |
| 命令行入口 + JSON 配置 + `--check-config` | ✅ |
| 测试（卡池边界、抽样、策略、配置） | ✅ |
| 模式 A（固定命中概率） | ❌ 已移除 |
| GUI（PySide6） | ⏳ 暂缓 |
| 历史记录（SQLite） | ⏳ 暂缓 |

## 安装与运行

```bash
python -m pip install numpy pytest

# 默认参数：8 级、50 金币、已持有 5 张、4 费、10 万次模拟
python main.py

# 8 级 4 费、已持有 7 张、当前 30 金币
python main.py --level 8 --cost 4 --owned 7 --gold 30

# 比较 10/20/30/40/50 金币预算
python main.py --level 8 --cost 4 --owned 7 --gold 30 \
               --budgets 10,20,30,40,50

# 关闭同费卡池策略，只追目标棋子
python main.py --level 8 --cost 4 --owned 7 --gold 30 --no-buy-same-cost

# 校验配置与数据文件
python main.py --check-config
```

运行测试：

```bash
python -m pytest tests/ -v
```

## 命令行参数

| 参数 | 默认 | 说明 |
| --- | --- | --- |
| `--level` | 8 | 玩家等级（2–9） |
| `--gold` | 50 | 单次模拟的初始金币 |
| `--owned` | 5 | 已持有目标棋子（0–9） |
| `--others-owned` | 0 | 其他玩家持有的目标棋子数量 |
| `--cost` | 4 | 目标棋子费用（1–5） |
| `--simulations` | 100000 | 每档预算的模拟次数 |
| `--budgets` | 空 | 逗号分隔的预算档位；为空时只跑 `--gold` |
| `--no-buy-same-cost` | 关 | 关闭同费买入；默认会在目标未出现时买同费其他英雄 |
| `--bench-limit` | 8 | 同费其他棋子的手牌上限 |
| `--max-copies-per-champion` | 2 | 同一同费英雄最多持有的张数 |
| `--shop-size` | 5 | 每次商店格子数 |
| `--refresh-cost` | 2 | 每次刷新费用 |
| `--no-purchase-cost` | 关 | 购买棋子不扣金币（会关闭同费买入） |
| `--pool-table` | `data/champion_pool.json` | 卡池数据路径 |
| `--odds-table` | `data/odds_by_level.json` | 等级费用概率表路径 |
| `--seed` | 随机 | 随机种子 |
| `--chunk-size` | 100000 | 每批并行推进的模拟局数 |
| `--progress` | 关 | 显示进度 |
| `--config` | 无 | 读取 JSON 配置，命令行参数优先 |
| `--check-config` | 关 | 只校验配置与卡池/等级表数据，然后退出 |

## 购买/卖出策略

- 目标棋子优先；
- **只有目标未出现时**，才购买同费用的其他英雄；
- 同一同费英雄最多持有 **2 张**；
- 同费其他棋子手牌上限 **8 张**（目标棋子不占这 8 格）；
- 金币不足时卖出同费棋子，**原价返还**金币并返还卡池；
- 目标棋子不卖；不购买其他费用的棋子。

## 配置项与游戏更新流程

游戏数据都在 `data/` 下，代码不写死数值：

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
python main.py --level 8 --cost 4 --owned 7 --gold 30
```

多赛季配置可以复制 `data/` 为一套目录，通过 `--config <season>/game_config.json` 选择，路径相对该配置文件解析。

## 输出说明

- **成功率 / 失败率**：成功局数占比；
- **95% 置信区间**：Wilson 区间，只反映抽样误差；
- **卡池 / 等级表**：报告头部会显示数据来源、版本与可信度；
- **目标初始剩余**：每英雄卡数 - 自己持有 - 其他玩家持有；
- **同费策略**：报告头部显示当前是否买同费、手牌上限、每英雄上限；
- **耗时**：本档预算的墙钟时间。

结果只代表「按给定假设持续刷新、购买目标与同费棋子」的成功率，不代表真实对局胜率。

## 目录

```text
main.py                 命令行入口
tft_sim/                引擎（models / engine / cli）
data/game_config.json   可配置默认值（假设数据）
data/odds_by_level.json 2–9 级费用概率（用户确认可信；版本待补）
data/champion_pool.json 1–5 费英雄数/每英雄副本数（可能有出入）
docs/PRD.md             产品需求原文
docs/design.md          技术设计
docs/rules-and-assumptions.md  规则口径与可信度
docs/test-plan.md       测试计划与验收映射
docs/todo.md            后续开发清单（优先级、验收、风险）
tests/                  pytest 用例
```

## 后续

完整待办见 [`docs/todo.md`](docs/todo.md)。

近期重点：

1. A9：多档预算曲线、边际收益、极低概率解读；
2. 引擎收尾：JSON 输出、性能基准；
3. 接入 PySide6 + SQLite 历史记录；
4. 核实模式 B 剩余的商店锁定/返还、特殊机制与赛季版本。
