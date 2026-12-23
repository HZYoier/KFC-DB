# 第 17 周交接｜从商品销量追到原料入库

成员 C · 2026-12-23 · 教学版本 v3.0，数据库 v1.3

## 课堂演示

先按[联调记录](../../result/stage4/c-receipt/live-replay.md)在空实验库生成模拟订单、训练并执行并发收货。保留该库，在仓库根目录运行以下只读查询。库名与预测日对应联调记录的示例，现场换库时同步调整。执行日期与预测日可以不同。

```powershell
& 'C:\Program Files\Microsoft SQL Server\Client SDK\ODBC\180\Tools\Binn\sqlcmd.exe' -S '.\SQLEXPRESS' -E -C -f 65001 -b -I -W -w 2000 -s '|' -d KFC_B4_C23VERIFY -i 'D:\DBLab\KFC-DB\result\stage4\c-receipt\trace.sql' -v PredictionDate=20261209
```

[追溯脚本](../../result/stage4/c-receipt/trace.sql)输出三组结果，按以下顺序讲解。

1. **哪次预测**。先看目标日、训练范围、数据版本和运行状态。取每个商品在目标日成功运行中最大的 run_id。所有商品必须同批且集合完整。较新的失败运行不会遮盖成功运行，局部重跑导致混批时拒绝收货。
2. **为何补 50 片**。商品 1、2 的次日预测分别向上取整为 18、16 件，套餐 5 为 8 份。每份套餐用两片鸡腿肉，原料 1 需求为 18 + 16 + 8 × 2 = 50 片。按批次和原料汇总 contribution。安全线和可售量均为 40 片，建议量为 50 + 40 − 40 = 50 片。
3. **是否真的收货**。按 feedback_id 看时间、商品范围、建议量、实际量、前后库存、原因、采购单和收货流水。鸡腿肉从 40 到 90 片，薯条从 1000 到 3550 克。其余四种原料可售量充足。对同一批鸡腿肉再请求一次，失败反馈保留原建议 50 片，实际量为 0。该请求在读取库存前被拒，库存快照为空。请勿累加各次尝试中的建议量。

失败反馈的 run_id 可能为空，混批拒绝时只指向候选批。检查成功收货时以 RECEIVED 为准。要演示提交前故障和回滚后独立记录，参见[补货测试](../../tests/stage4/c_restock.sql)与[故障证据](../../result/stage4/c-receipt/README.md)。该测试须另用全新种子库。

## 学期工作如何衔接

| 阶段 | C 的工作 | 后续如何使用 |
| --- | --- | --- |
| 设计与 ER 建模 | [库存、权限和审计](../库存权限数据字典.md)按原料关联库存、流水、建议和采购单 | 一种原料可以有多张历史建议。过滤唯一索引只限制开放建议，不能将历史关系画成一对一 |
| 规范化、迁移与 Web | [规范化检查](../stage2/c-normalization.md)、[基线与迁移](../stage2/migration-guide.md)、员工登录和库存页面 | 页面调用受控过程。业务审计记录操作人和动作，后续数量审计记录库存行前后值 |
| 数据库程序与并发 | 库存调整、补货函数、审计触发器、收货和[并发实验](../stage3/concurrency.md) | 订单制作与收货反向持锁时产生死锁。实验按原料 ID 同序取锁后，双方均能提交。第四阶段沿用创建、提交、审批、收货过程 |
| 数据调用与分析 | [库存域两轮复核](c-nl2sql-inventory-review.md)、销量对账、预测写回和收货反馈 | 已结算商品按售卖行计件，预测后展开配方。保留当批配方和库存快照，避免用后来变化的配方解释历史采购 |

## 交给 A 的代码索引

以下按讲解中的提交名称对照仓库源文件。最终包由 A 统一组织。部署时保留原脚本顺序，避免重复创建对象。

| 讲解列项 | 仓库入口 |
| --- | --- |
| procedure.sql、function.sql | [21a](../../sql/stage3/21a_master_programmability.sql)、[21b](../../sql/stage3/21b_order_programmability.sql)、[21c](../../sql/stage3/21c_inventory_programmability.sql) |
| trigger.sql | [订单完成](../../sql/stage3/22b_order_triggers.sql)、[库存审计](../../sql/stage3/22c_inventory_triggers.sql) |
| window_query.sql、recursive_query.sql | [23a](../../sql/stage3/23a_window_queries.sql)、[23b](../../sql/stage3/23b_window_queries.sql)、[24b](../../sql/stage3/24b_recursive_query.sql) |
| order_transaction.sql、restock_transaction.sql | [订单完成](../../sql/stage3/25b_tx_order_completion.sql)、[第三阶段收货](../../sql/stage3/25c_tx_replenishment_receipt.sql)、[第 17 周预测收货](../../sql/stage4/33_restock_transaction.sql) |
| 隔离、等待、死锁 | [26a](../../sql/stage3/26a_isolation_experiment.sql)、[26b](../../sql/stage3/26b_order_concurrency.sql)、[26c](../../sql/stage3/26c_lock_deadlock_experiment.sql)、[真实业务并发](../../tests/stage3/c_concurrency/run_c_business_concurrency.py) |

组级 README 还需收齐两条流程的执行步骤、数据集生成与训练预测代码结构图。报告按设计、实验过程和总结编排，附两轮提示与结果、数据说明、模型输出、运行和反馈记录、分工、展示材料、AI 辅助记录及个人总结。C 的[个人总结草稿](c-course-summary.md)供本人确认。
