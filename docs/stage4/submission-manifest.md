# 第四阶段与全学期提交清单（教学 v3.0）

> 属主：A。把仓库中分散在 `sql/stage4/`、`tools/`、`tests/stage4/`、`docs/stage4/`、`result/stage4/` 的交付映射到课程最终提交物。教学阶段名 **v3.0**；数据库增量 v1.2 预测写回、v1.3 补货回放，展示主库仍为 v1.1。原始证据不复制改写，包过大时按讲解发送到课程邮箱并说明获取方式；本仓库不含 key/口令/桌面讲解原文。

## 1. 提交物总览

| 课程要求 | 本仓位置 | 状态 |
| --- | --- | --- |
| 环境、依赖、输入输出、目录、脚本顺序、NL2SQL 与预测补货复现 | [README.md](../../README.md) 第四阶段章节；[dataset-notes.md](dataset-notes.md)、[c-week17-handoff.md](c-week17-handoff.md) | 已集成 |
| 代码目录：过程、函数、触发器、窗口/递归查询、订单与补货事务、隔离/并发/死锁、第四阶段脚本 | `sql/stage1—4/`、`tools/`、`tests/`；下表按教学文件名映射 | 已有；最终打包脚本按表合并/归档 |
| 结果目录：两轮 NL2SQL、两套数据、模型训练/预测、写回、回补与失败记录 | `result/stage4/`（各域 README 索引） | 已交付 |
| 阶段报告：设计、实验过程、实验总结 | [reports/阶段报告.md](reports/阶段报告.md) | 已落稿 |
| 展示材料（汇报提纲、逐页讲解、只读演示顺序、答辩问答） | [presentation.md](presentation.md) | 已落稿 |
| 训练预测代码结构图 | [prediction-pipeline.svg](prediction-pipeline.svg)，并嵌入 README 第四阶段 | 已出图 |
| 组内分工 | [team-division.md](team-division.md) | 已落稿 |
| AI 使用记录 | [docs/AI使用记录.md](../AI使用记录.md) | 持续追加，A/B/C 第四阶段记录在内 |
| 每人课程总结 | [A](a-course-summary.md)、[B](b-course-summary.md)、[C](c-course-summary.md) | 均为独立成篇；B 原文从 [b-validation.md](b-validation.md) 第五节原样抽取 |
| 最终提交目录/压缩包 | `tools/build_stage4_submission.py` | 生成物不入库，按需输出到桌面或临时目录 |

## 2. 代码目录映射

### 2.1 全学期汇总文件名

| 教学文件名 | 本仓源文件 | 说明 |
| --- | --- | --- |
| `procedure.sql` | `sql/stage3/21a_master_programmability.sql`、`21b_order_programmability.sql`、`21c_inventory_programmability.sql` | 仅合并第三阶段过程/函数，按 21b→21a→21c 顺序部署；第四阶段数据/预测/回补脚本不混入这个历史合并文件，单独列在下方职责表并在包内 `code/stage4/` 保存 |
| `function.sql` | 21a/21c 内联 TVF 提取；21b 已先建视图 | 只在第三阶段基线上执行；第四阶段无新增独立函数 |
| `trigger.sql` | `sql/stage3/22b_order_triggers.sql`、`22c_inventory_triggers.sql` | 完成日期/终态校验、库存审计；第四阶段不新增业务触发器 |
| `window_query.sql` | `sql/stage3/23a_window_queries.sql`、`23b_window_queries.sql` | 第三阶段窗口分析保留 |
| `recursive_query.sql` | `sql/stage3/24b_recursive_query.sql` | 套餐递归，第三阶段已验 |
| `order_transaction.sql` | `sql/stage3/25b_tx_order_completion.sql` | 制作完成实扣事务 |
| `restock_transaction.sql` | 第三阶段 `25c_tx_replenishment_receipt.sql`；第四阶段另存 `code/prediction_restock_transaction.sql`（源 `sql/stage4/33_restock_transaction.sql`） | 33 以最新同批有效预测驱动全量收货与独立反馈，是独立教学回放入口，不改 25c 历史对象 |
| 隔离/等待/死锁 | `sql/stage3/26a_isolation_experiment.sql`、`26b_order_concurrency.sql`、`26c_lock_deadlock_experiment.sql`；`tests/stage3/c_concurrency/run_c_business_concurrency.py`；`tests/stage4/c_live_replay.py` | 前三个为阶段三实验；第四阶段新增并发收同一预测批的验真 |
| 权限/迁移/验收入口 | `sql/stage3/20_schema_v1_1.sql`、`run_stage3.sql`、`verify_stage3.sql`；`sql/stage4/run_stage4.sql`、`tests/stage4/c_prediction.sql`、`c_restock.sql` | 版本迁移按记录执行，不无条件删库 |

### 2.2 第四阶段源文件职责

| 周次 | 文件 | 职责 |
| --- | --- | --- |
| 14 | `tools/nl2sql.py`、`tools/check_nl2sql.py` | 多 provider 生成、本地 key、脱敏元数据；单 SELECT 校验、参数绑定、基线执行与回滚探针 |
| 15 | `sql/stage4/30b_daily_sales.sql`、`week15_history_schema.sql`、`feature_dataset.sql`；`tools/build_week15_dataset.py`、`b_sales_export.py`、`b_stage4_lab.py`、`b_stage4_check.py` | 日销量表/独立实验历史；日历补零、结算口径、时间切分、CSV/库对账、故障注入联调 |
| 16 | `tools/train_predict.py`、`tests/stage4/test_train_predict.py`、`sql/stage4/31_prediction_schema.sql`、`32_prediction_writeback.sql`、`run_stage4.sql` | 读取/CSV → 按商品线性模型 → 原始/非负/取整 → 系数/测试明细 → 版本化写回或 FAILED；C 的四表、视图、过程、角色 |
| 17 | `sql/stage4/33_restock_transaction.sql`、`tests/stage4/c_restock.sql`、`c_live_replay.py`、`result/stage4/c-receipt/trace.sql` | 同批完整校验、事务回放、失败独立反馈、并发幂等、只读追溯 |

### 2.3 部署顺序（仅在实验库）

1. 空实例按仓库 README 完成第一阶段 `run_all` 到 v0.1；
2. `capture_baseline` → `run_migration` 到 v1.0 → `run_stage3` 到 v1.1；
3. 在目标和数据同库的实验实例执行 B 的 `30b_daily_sales.sql`（先建 `Stage4DailySales`，使结构摘要包含它）；
4. `run_stage4.sql` 升 v1.2（31/32 在同一事务；`prediction_writer` 只授权写回/读预测）；
5. `33_restock_transaction.sql` 升 v1.3；
6. 用 `feature_dataset.sql`/B 工具发布数据并校验，再训练 `--test-days 18 --write`；
7. 仅管理员在教学实验库调用 `sp_replay_prediction_receipt`，再运行只读 `trace.sql`。以上脚本含 `USE KFC_DB` 或保护断言，实际一次性库名不同时只能在副本临时替换目标库名，不得把测试采购写进展示主库。

## 3. 结果目录与证据索引

| 内容 | 入口 | 摘要 |
| --- | --- | --- |
| NL2SQL 首轮 | [`result/stage4/nl2sql-round1/`](../../result/stage4/nl2sql-round1/) | 15 原始回答/元数据/实际提示、基线、回滚探针、人工修订；严格正确10 |
| NL2SQL 次轮 | [`result/stage4/nl2sql-round2/`](../../result/stage4/nl2sql-round2/) | 同结构；严格正确13，Q05/Q14回退留痕 |
| 分析与 prompt | [`nl2sql-analysis.md`](nl2sql-analysis.md)、[`prompt-v1.md`](prompt-v1.md)、[`prompt-v2.md`](prompt-v2.md) | 判分口径、错误归因、人工修订、复现 |
| 两套数据 | [`result/stage4/dataset/`](../../result/stage4/dataset/)、[`b-settled/`](../../result/stage4/b-settled/) | 各 full/train/test CSV 540/432/108 行；版本与对账；`b-trace.csv`、`b-integration.txt` |
| 模型归档 | [`dataset/b-model.json`](../../result/stage4/dataset/b-model.json)、[`b-settled/b-model.json`](../../result/stage4/b-settled/b-model.json) | 六款次日值、8 系数、逐日18测试实际/预测、MAE/RMSE |
| 模型脚本与 A 复核 | [`result/stage4/prediction/README.md`](../../result/stage4/prediction/README.md)、`a-training-script-check.txt`、`a-unit-tests.txt`、`a-real-data-review.txt` | 12/12；一次性库成功/负值/失败/回补；归档逐字节复现与独立复算 |
| 写回 v1.2 | [`docs/stage4/c-prediction-writeback.md`](c-prediction-writeback.md)、[`result/stage4/c-prediction/README.md`](../../result/stage4/c-prediction/README.md) | 9/0；异常注入明细回滚；角色权限与版本摘要 |
| 回补 v1.3 | [`result/stage4/c-receipt/README.md`](../../result/stage4/c-receipt/README.md)、[`live-replay.md`](../../result/stage4/c-receipt/live-replay.md)、[`trace.sql`](../../result/stage4/c-receipt/trace.sql) | 9/0、12/0、追溯7/0；两笔实收、并发一次成功、失败隔离 |
| 历史阶段结果 | `result/stage1—3/` | 仍作项目基线证据，不被第四阶段覆盖 |

## 4. 一键复跑思路

详细命令在 README 与各域说明；此处给出最短验证路径：

```bash
# 纯本地，不发 API、不需要数据库
./.venv/Scripts/python.exe -m unittest tests/stage4/test_train_predict.py -v

# B 数据归档 → A 脚本；输出到仓库外新文件后与归档比 SHA-256
./.venv/Scripts/python.exe tools/train_predict.py --csv result/stage4/dataset/full.csv --test-days 18 --dataset-version b4-sim15026-20261208-E9605F56612BCFC5DAD50652 --out /tmp/a-sim-model.json

# 本地有 key 时才真实调用，证据已归档；重跑会覆盖同名结果，建议先复制目录
./.venv/Scripts/python.exe -I tools/nl2sql.py --round 1
./.venv/Scripts/python.exe -I tools/nl2sql.py --round 2
./.venv/Scripts/python.exe tools/check_nl2sql.py --round 1
./.venv/Scripts/python.exe tools/check_nl2sql.py --round 2
```

真实数据库全链（建实验库、模拟历史、训练写回、并发收货、故障回滚、追溯）以 B 的 [`tools/b_stage4_check.py`](../../tools/b_stage4_check.py) 和 C 的 [`live-replay.md`](../../result/stage4/c-receipt/live-replay.md) PowerShell 命令为准；都只对未占用的实验库执行，涉及实际收货提交。NL2SQL 生成需要本地 `.env.stage4`，该文件永不打包。

## 5. 打包与保密检查

- 最终目录结构：`README.md`；`code/`（按上表合并的 SQL、全部 `sql/stage4`、`tools`、`tests/stage4` 及实验脚本）；`result/`（`result/stage4` 原文，可选附历史阶段结果）；`report/`（组级报告、分工、提交清单、A/B/C 总结与说明、AI使用记录及相关设计文档）。
- 不复制 `.git/`、`.venv/`、`__pycache__/`、`.env`、`.env.stage4`、`.demo/`、`docs/成员A任务清单.md`、桌面 `.docx`、数据库备份或仓库外合成夹具。`.env.stage4` 被忽略且未进入 Git 历史。
- 原始 `.txt/.csv/.json` 保留字节；若编辑器改变换行，模型字节比较可能不同，应先 `git checkout` 证据文件而不是篡改归档。提交前 `git status` 应干净，工具/模型/AI 名称不作为提交合作者。
- 最终压缩包可由 `tools/build_stage4_submission.py --output <空目录>` 生成；脚本拒绝覆盖已有目录或读取密钥，生成物位于仓库外，是否上传/发送由用户决定。
