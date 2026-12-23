# 第 15 周商品每日销量数据说明

## 预测目标与范围

本实验为下一周的次日销量预测准备数据。预测目标是每个商品下一自然日卖出的件数，按售卖明细的数量求和。单品用件计，套餐用份计。完整样本的日期是 2026-09-10 至 2026-12-08，覆盖 90 天。商品范围取自 KFC-DB 演示库的 6 个启用商品，包括两款鸡腿堡、薯条、可乐、双人分享餐和鲜蔬沙拉。

销量沿用第三阶段的已结算口径，按订单完成日期归属。自取以 `PICKED_UP` 计入，外送以 `COMPLETED` 计入。只汇总 `SELLABLE` 行。套餐作为一个商品统计，内部组件参与原料消耗。取消订单不计销量。SQL 用日期表与商品交叉连接，再连接已有销量，所以同一商品同一天只有一行，无销售时记为 0。

## 历史数据从哪里来

商品、原料和配方读取 `KFC_DEMO_V11` 的主数据。订单和库存历史为固定种子生成的合成数据，本次留档使用独立的 `KFC_WEEK15_DATA` 数据库，复跑默认按实验库名分配模拟库。模拟数据包括自取、外送和取消，套餐另有组件明细。期初库存由上一日结存加当日开门前入库量得到，营业中按实际成交明细和配方实扣。本次模拟在日内结清预留，因此每日开门锁定量为 0。

生成器对工作日、周末和节日设置不同需求。节日特征标记 10 月 1 日国庆当天。本实验的标签口径仅覆盖该日期，调休和连休日期沿公历星期归入工作日或周末。实测日均销量分别为工作日 77.68 件、周末 104.77 件、节日样本 127 件。节日平均只有 1 天样本，适合演示特征区分。

## 数据字段

| 字段 | 含义 |
| --- | --- |
| `sale_date` | 销量所属的自然日，按订单完成日期统计 |
| `product_id` | KFC-DB 商品编号 |
| `product_name` | 商品名称 |
| `product_type` | `SINGLE` 单品或 `COMBO` 套餐 |
| `weekday_no` | 周一为 1，周日为 7，按固定周一计算，不受 DATEFIRST 影响 |
| `split` | train 或 test，日期统一切分 |
| `dataset_version` | 来源、截止日和按日期及商品排序后的内容摘要，供 prediction_run 关联导出版本 |
| `is_weekend` | 公历周六或周日为 1 |
| `is_holiday` | 本实验的国庆当天标记为 1 |
| `opening_sellable_units` | 开门时由原料可用量与商品配方推得的单商品最大可售量。不同商品可能共用原料，这列不可跨商品直接相加 |
| `sold_qty` | 当日售出的件数或份数，是预测标签 |

`opening_sellable_units` 使用日初快照。第 16 周如果在前一日就预测次日销量，需要按当时已知的库存和预计入库准备该特征，或选用已知的滞后库存。

## 按时间划分

| 数据文件 | 日期 | 行数 |
| --- | --- | ---: |
| `full.csv` | 2026-09-10 至 2026-12-08 | 540 |
| `train.csv` | 2026-09-10 至 2026-11-20，前 72 天 | 432 |
| `test.csv` | 2026-11-21 至 2026-12-08，后 18 天 | 108 |

三个文件按日期、商品编号排序。切分点按自然日确定，同一天的六个商品都属于同一份数据。文件使用带 BOM 的 UTF-8，表头一致。

## 两套样本的区别

本次固定以 2026-12-08 为最后一个完整营业日，预测 12 月 9 日。在截止日及以前有过结算记录、目前仍启用的商品进入样本。停用商品整段排除，窗口前有销量但窗口内没卖出的商品仍保留 90 行。模拟库只收录启用商品，每个商品都生成过成交明细。

| 来源 | 完整导出 | 结算件数 | 零销量行 | 使用场景 |
| --- | --- | ---: | ---: | --- |
| 本机演示库已有订单 | [b-settled](../../result/stage4/b-settled/full.csv) | 24 | 530 | 用项目原始结算视图核对，训练期没有成交，六款预测均为 0 |
| 订单生成器 | [dataset](../../result/stage4/dataset/full.csv) | 7745 | 38 | 测试周期差异、回归预测与补货事务 |

演示库只有当前库存，历史日初可售量留空。模拟库另建精简结算视图，按相同规则统计，并用生成时独立计数器、配方实扣及跨日结存再次核对。两套均调用 C 的 `settled_sales`、`read_export` 与 `check_exports`，只给单独加载的检查模块替换本机连接地址。若改日期后窗口里没有国庆，脚本会跳过 C 要求三个分组都有样本的均值检查，保留逐日销量及切分核对。

## 复现

需要 Python 3.11+、requirements.txt 中的 pyodbc、ODBC Driver 18、sqlcmd、支持 ISJSON ARRAY 的 SQL Server 2022 或更高版本。使用有建库权限的 Windows 测试账号，在仓库根目录运行。源库须有项目 v1.1 结算视图、相同商品和配方，以及截止日以前的已结算订单。可将 `--catalog-db` 换成本机符合条件的 KFC_DB。训练程序默认使用 Windows 身份，本轮未设置专用登录环境变量。

```powershell
.\.venv\Scripts\python.exe -X utf8 tools\b_stage4_check.py --server 'localhost\MSSQLSERVER2' --catalog-db KFC_DEMO_V11 --database KFC_B4_REPLAY --end-date 2026-12-08
```

每次全量回放使用未占用的 `KFC_B4_*` 库名。脚本在临时目录内替换部署脚本的目标库名，执行第一阶段到 v1.1、[30b 建表](../../sql/stage4/30b_daily_sales.sql)、C 的 run_stage4 和 33。先建销量表，便于 C 的 v1.2/v1.3 结构摘要包含该表。最后的故障注入、角色检查与实际收货只针对新建库。模拟库默认名为目标库名加 `_HISTORY`，示例对应 `KFC_B4_REPLAY_HISTORY`。指定已存在的模拟库时会校验表名集合并刷新其中的历史数据，保留旧实验请用新名字。全量入口可追加 `--history-db KFC_WEEK15_GROUP2 --output .\scratch\group2`。该目录下的 b-settled 和 dataset 分别保存两套 CSV、训练结果与核对记录。单独调用生成器时，`--output` 直接指向一套 CSV 的目录。历史库须以 KFC_ 开头，不能和源库或预测库重名。

### A、C 没有演示库时

以下命令使用全新实验库的种子商品生成模拟历史，无需复制任何演示账号、订单或备份。将实例名换成本机地址。第一条只需部署一次。

```powershell
$server = 'localhost\MSSQLSERVER2'
$py = '.\.venv\Scripts\python.exe'
& $py tools\b_stage4_lab.py --server $server --database KFC_B4_LAB
& $py tools\build_week15_dataset.py --server $server --database KFC_B4_LAB --catalog-db KFC_B4_LAB
& $py tools\train_predict.py --server $server --database KFC_B4_LAB --test-days 18 --write --out result/stage4/dataset/b-model.json
```

### 数据接口

- [feature_dataset.sql](../../sql/stage4/feature_dataset.sql) 在已部署 30b 的实验库执行。单独运行取当前库截至服务器昨日的 90 天，替换当前快照。需要固定日期时，先在同一连接执行 `EXEC sys.sp_set_session_context N'b_end','20261208';`。直接运行前确认当前库和日期，查看已有结果只需 SELECT。
- [生成器](../../tools/build_week15_dataset.py) 默认使用固定种子。如需读取已有订单，传 `--settled --catalog-db 源库名`。[导出脚本](../../tools/b_sales_export.py) 在目标库执行同一 SQL，并校验数据库和三个 CSV。原料配方按套餐子项用量累加，日初可售量取各原料可制份数的最小值。
- A 直接读 `dbo.Stage4DailySales`，当前表只保留一个版本。实际输入字段为 product_id、sale_date、sold_qty、is_holiday、dataset_version。训练脚本自己派生星期、周末和滞后特征，必须传 `--test-days 18`。测试时逐日使用此前已知的销量，不能把它解读成一次预测未来 18 天。跨到 10 月 1 日时，联调脚本也给预测日传入 holiday 参数。
- C 按 run_id 保存预测、配方和建议。新快照不会覆盖预测历史。重建其他日期前，应按版本另存当前导出，固定路径重跑会刷新文件。核对见[模拟数据检查](../../result/stage4/dataset/b-reconciliation.txt)、[演示数据检查](../../result/stage4/b-settled/b-reconciliation.txt)、[质量报告](../../result/stage4/dataset/quality_checks.txt)及[联调记录](b-validation.md)。
