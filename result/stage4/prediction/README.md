# 第 16 周 A 侧训练脚本检查与接口实测

2026-12-20 初检；2026-12-25 更新。对象：[`tools/train_predict.py`](../../../tools/train_predict.py) 与纯标准库测试 [`tests/stage4/test_train_predict.py`](../../../tests/stage4/test_train_predict.py)。本目录保存 **A 侧脚本自检与复核证据**；初检时 B 的日销量数据尚未到货，下方合成样例只验证脚本/取整/失败登记，不是预测成绩。

2026-12-23 B 交付 `dbo.Stage4DailySales`、两套 90 天 CSV、模型输出与联调记录，C 随即用真实六款商品数据完成训练→写回→并发收货→反馈追溯（[C 联调验收](../c-receipt/live-replay.md)）。**正式模型输出与追溯结果归 B/C 的证据目录**：[模拟数据模型 `dataset/b-model.json`](../dataset/b-model.json)、[已有订单模型 `b-settled/b-model.json`](../b-settled/b-model.json)、[回补追溯 `dataset/b-trace.csv`](../dataset/b-trace.csv) 与 `dataset/b-integration.txt`。A 2026-12-25 已独立从归档 CSV 重算，两套 JSON 均逐字节复现，详见下方“真实数据到货后的独立复核”。

## 交接背景与修正

C 在 `result/stage4/c-receipt/README.md` 用固定 CSV 验证了写回/回补链路，并指出 A 脚本三点：负原值在保存前被截成非负、样本不足等训练失败不调用失败入口、输出只有汇总指标。对应修正如下。

| 项目 | 原问题 | 修正与口径 |
| --- | --- | --- |
| `raw_qty` 原值 | `raw=max(0,predict)` 后再写，负预测原值丢失，无法区分“模型原本为负”和“原本为零”。 | `normalize_raw` 不再截负，只检查有限值、量化为 `DECIMAL(19,9)` 同精度；`derived_quantities` 另算 `predicted_qty=max(raw,0)` 与 `rounded_qty=CEILING(predicted_qty)`。负原值保留并写回数据库。 |
| 浮点尾差抬高取整 | 固定日销量 1、5 的线性模型输出约为 `1.000000008`、`5.000000041`，直接向上取整成 2、6，沿 BOM 放大为多补货。 | 正原值若落在整数附近、相对差 `<=1e-6×max(1,|raw|)` 且绝对差不超过 `0.001` 件，则把数值噪声吸附到该整数，再按 9 位小数量化。真正的小数如 1.2 仍向上取整 2；`10000.002` 距整数超过容差仍取整 10001；负原值不做此吸附。仅影响浮点边界，不改变回归训练或损失函数。 |
| 模型参数与测试明细 | 每商品只输出 train/test 行数、MAE、RMSE，无法逐条追溯实际值与预测值，也没保存系数。 | `results[]` 每商品记录 `raw_qty/predicted_qty/rounded_qty/model`、`coefficients`（8 个特征名到系数）或回退时的 `fallback_mean`；`evaluation[]` 同样保存模型参数，并新增按日期升序的 `test_predictions[]`，每行 `sale_date/actual_qty/predicted_raw/predicted_qty`。MAE/RMSE 仍对非负 `predicted_qty` 计算。 |
| 失败也可追溯 | `--write` 遇 3 天数据样本不足直接退出 1，`prediction_run` 无 FAILED 记录。 | 已读取到数据行并确定预测日/版本后，训练、预测、本地输出或序列化异常在 `--write` 下调用 `sp_write_prediction`：`@expected_count=0`、`@results=NULL`、脱敏且非空的 `@failure_reason`（最多 2048 字符），随后仍退出 1。FAILED 的 `train_start/train_end` 暂记已观测数据最小/最大日期，仅用于诊断，不冒充实际拟合区间；成功运行两端才是实际训练起止。 |
| 写回异常不重复登记 | 原脚本只笼统捕获并退出，失败阶段难区分。 | 连接/读取前尚无行与日期时无法经同一入口登记，只打印 `WARN`；已加载元数据的失败正常登记。若 `sp_write_prediction` 自己校验失败，它已回滚明细并保留一条 FAILED 后抛错，脚本只报错退出，不再调用第二次。完整 traceback 不写库，原因会屏蔽密码/`PWD=` 并压缩空白。 |

成功输出的顶层结构仍为 `prediction_date/train_start/train_end/test_start/dataset_version/model_name/model_version/results/evaluation`，传给 C 的 JSON 仍严格只有每商品 `product_id/raw_qty`。`--write` 仍使用 C 的 `autocommit=True` 专用连接契约。

## 实测结果

### 纯函数与异常路径：12/12

```bash
./.venv/Scripts/python.exe -m unittest tests/stage4/test_train_predict.py -v
```

实际输出见 [`a-unit-tests.txt`](a-unit-tests.txt)。覆盖负原值不截断、真小数仍进一、接近整数的浮点噪声、负数极小值、非有限/超精度范围拒绝、固定需求系数与测试明细、真实线性模型负预测、历史不足、失败入口只调一次、无元数据不伪造登记、原因脱敏截长。

### 真实 SQL Server 副本：成功 / 负原值 / FAILED / 数据库拒绝 / v1.3 回补

完整查询输出见 [`a-training-script-check.txt`](a-training-script-check.txt)。做法：对本机 `KFC_DB`（v1.1）做 `COPY_ONLY` 备份并还原为一次性库 `KFC_DB_A_PREDTEST`；原始 `sql/stage4/run_stage4.sql` 和 `33_restock_transaction.sql` 仅替换 `USE` 目标后部署到副本，C 的源文件未改。三个 CSV 是仓库外临时夹具，只作接口证据；结束后临时夹具、一次性库和备份均已清除，主库未升级也未写预测数据。

| 场景 | 输入与调用 | 实际结果 |
| --- | --- | --- |
| 固定需求，正常写回 | 2026-09-19～12-17 共 90 天，商品 1 每日 1、商品 5 每日 5；`--test-days 20 --dataset-version a-fixed-v1 --write` | 退出 0，`run_id=1 SUCCESS`；`prediction_date=2026-12-18`，`train_start=2026-09-19`、`train_end=2026-11-27`、测试 20 条、训练每商品 70 条。数据库 `prediction_result`：商品 1 `raw=predicted=rounded=1`，商品 5 为 `5`（均 9 位小数存储）。原料 1 需求 11、安全线 40、可售 40、建议 11；原料 2 需求 11、安全 40、可售 398、建议 0；其余原料库存充足建议 0。按存储的 `rounded_qty×qty_per_sale` 复算，五项需求/建议全部一致。 |
| 真实模型负原值 | 商品 1，60 天 `max(0,int(30*sin(2πi/7)))`，2026-09-01～10-30；`--test-days 5 --dataset-version a-negative-v1 --write` | 退出 0，`run_id=2 SUCCESS`。本地 JSON `raw_qty=-3.298610366, predicted_qty=0.0, rounded_qty=0`；数据库 `raw_qty=-3.298610366`、`predicted_qty=0E-9`、`rounded_qty=0`，原值保持负数。8 个模型系数在输出中；测试 5 条逐日记录，其中 1 条预测原值为负，所有非负预测值均 `>=0`，MAE/RMSE 为数值。相关原料需求与建议均为 0。 |
| 训练失败也登记 | 仅 3 天 2026-12-01～03；`--dataset-version a-short-fail --model-version short-v1 --write` | 退出 1，打印 `PredictionError: 历史日期不足，至少需要 6 天数据`；随后 `writeback run_id=3 status=FAILED failure_reason=PredictionError: 历史日期不足，至少需要 6 天数据`。数据库保留该 FAILED 运行，预测日 2026-12-04、观测起止 12-01/12-03；`prediction_result/usage/suggestion` 对该 run 均 0 行，本地预测 JSON 未生成。 |
| 数据库侧拒绝只记一次 | 30 天虚构商品 999（不满足 `Product` 外键）；`--dataset-version a-db-reject --model-version reject-v1 --write` | 退出 1，打印 C 过程的写回失败；`prediction_run` 中该版本恰 1 条 `run_id=4 FAILED`，原因是外键冲突；三张明细表对 run4 均 0 行，没有脚本二次补记。 |
| 新取整结果交给 v1.3 | 对副本的 run1 调 `sp_replay_prediction_receipt '20261218',1,N'[1,5]'` 与原料 2 同参调用 | 原料 1 `RECEIVED`：建议 11、实收 11、收货前 40、收货后 51，生成采购单 `CLOSED`，库存流水 `RECEIPT +11`，库存现有量 51、锁定量 0；原料 2 建议为 0，只记 `SKIPPED`，不改库存、不建采购单。反馈关联 `run_id=1`、`dataset_version=a-fixed-v1`。 |

固定需求样例的 MAE=0 是数据构造下的拟合校验，不是模型效果结论；C 原记录里旧脚本在该样例得到 `raw≈1.000000008/5.000000041 → rounded=2/6 → 原料 1 建议 14`，修正后为 `raw=rounded=1/5 → 需求 11 → 建议 11 → 实收 11`。说明浮点尾差确实会沿套餐 BOM 放大，噪声处理与 C 的回放接口已经在一个副本里衔接验证。

## 复现与边界

```bash
# 不需要数据库的 12 项单元测试
./.venv/Scripts/python.exe -m unittest tests/stage4/test_train_predict.py -v

# B 交付数据表后，读取数据库并按 C 契约写回（主库需先由负责人升级到含 v1.2 的版本）
./.venv/Scripts/python.exe tools/train_predict.py --server localhost --database KFC_DB --write

# 仅验证接口时可用仓库外固定 CSV 指向一次性库；不要指向主库做夹具写入
./.venv/Scripts/python.exe tools/train_predict.py --server localhost --database <一次性库> --csv <固定样例.csv> --dataset-version <版本> --out <仓库外.json> --write
```

## 真实数据到货后的独立复核（2026-12-25）

对象为 B 提交的不可变 CSV/JSON 与 C 的联调记录；A 没有修改 B/C 的任何源文件或产物。完整数值输出见 [`a-real-data-review.txt`](a-real-data-review.txt)。

1. **逐字节复现**：用 `tools/train_predict.py --csv <归档 full.csv> --test-days 18 --dataset-version <归档版本> --out <仓库外临时文件>` 分别重跑两套数据，退出均为 0。模拟数据归档与重跑 SHA-256 同为 `7c90961825b5140a9b3a184c555848a098b9a06c29adf15013f0b467287ed391`；已有订单导出同为 `04619843b743a22d74b8043fe6749aa50bf4a097d3869a4736ce481af9f081ca`，均 `byte_identical=True`。固定样例只是契约验证；这两套 540 行归档才是交付的模型结果。
2. **数据边界**：两套各自 6 个商品×连续 90 天=540 行，`full.csv` 是 `test.csv` 的母集，`test.csv` 108 行日期均为 2026-11-21～12-08。归档 `train_start=2026-09-10`、`train_end=2026-11-20`、`test_start=2026-11-21`、`prediction_date=2026-12-09`；每商品训练 72 行、测试 18 行，测试期不进入系数拟合。
3. **从系数独立重算**：只读归档 CSV 的日期、销量和节假日标记及 JSON 的 8 个系数，按星期、周末、3 个滞后和前 7 日均值逐日重算。两套共 216 条测试记录与 12 个次日值均与归档吻合，测试原值最大绝对差 `5.0e-10`（9 位小数量化范围）；MAE/RMSE 用逐日实际与非负预测重算，与归档保留 6 位小数的差异均小于 `5.0e-7`。次日 `raw_qty/predicted_qty/rounded_qty` 六款分别为 18/16/17/13/8/8；特征只使用目标日之前已知销量，多步测试是逐日 known-actual 评估，不是一次性盲测未来 18 天。
4. **两类数据如实区分**：已有订单导出在训练窗内无成交，六款次日原值均为 0、测试实际合计仅 24 件，所以只用于验证结算口径与零销量补行，模型是一个诚实的零基线，不能宣称预测效果好；模拟数据测试实际合计 1565 件，六款次日预测 17.640549962、15.914744975、16.516226575、12.852911621、7.971048192、7.050608658，测试 MAE 5.977525、4.495886、4.508007、4.495703、2.770343、3.429146。模拟订单是固定种子合成历史，不代表真实门店经营效果，且仅作教学决策演示。
5. **补货口径复核**：`b-trace.csv` 17 行是“商品×原料贡献”，不是 17 次入库。按原料汇总 `contribution=rounded_qty×qty_per_sale`：原料 1/2/3/4/5/6 需求为 50/50/2220/1360/2550/8700；建议 `max(0,需求+安全线−可售)` 得 50/0/0/0/2550/0。鸡腿肉 18+16+8×2=50、薯条 17×150=2550；只有原料 1、5 `RECEIVED`，现有量 40→90、1000→3550，流水 `+50/+2550`，其余 `SKIPPED`。同一原料的 demand/actual 在多商品行使重复出现，不可按明细行累加；C 的最终成功批 run_id=1，B 的独立实验库追溯为 run_id=2，按数据版本和业务键对应，不跨库硬拼 run_id。

至此训练数据、模型归档、写回、原料建议、补货回执与失败回滚均有三人独立证据；本机主库 `KFC_DB` 仍是 v1.1 展示库，不把实验库的合成采购写进主库。组级报告与最终提交包由 A 统一汇总。

工作区字节 SHA-256（2026-12-20）：`tools/train_predict.py` = `483ba26c16b6b68c3d9d88f794eebf6088c50f82ac0fb4a73d6d03b9755dffed`；`tests/stage4/test_train_predict.py` = `420b90761d3103f234172feeb9248966958b0c83a58d8e1af7201f893e7a38d7`。
