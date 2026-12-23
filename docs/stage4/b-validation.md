# 第四阶段 · 成员 B 的订单与销量联调记录

张奕希　24325328

## 一、先确定一份套餐到底算几件

我从订单明细开始核对。双人分享餐里有两种汉堡和两杯可乐，如果把子项也加进销量，一份套餐就会统计成五件。我的做法是按完成时间筛出已自取和已送达的订单，统计销售时只加 SELLABLE 行。等到算原料时，再根据套餐配方展开子项。这两个计算用同一张订单，最后统计的单位不同。

我重新执行了 A 保存的两轮 SQL，选了和订单有关的五道题。Q02 在 9 月 10 日至 12 月 8 日查到 12 单、24 件，折后净额 577.17 元。Q07 按自取、外送分成两组。Q09 查出了双人分享餐的三种子项。其余两题在第一轮出了问题。

| 问题 | 第一轮 | 第二轮和核对办法 |
| --- | --- | --- |
| Q08 支付与退款 | 只查 SUCCESS，20 笔，退款 0 元 | 加上曾支付成功又退款的 REFUNDED，共 26 笔，退款 240.15 元。按支付方式和 Payment 表核对 |
| Q15 按手机号查单 | SQL 固定了手机号，返回 0 笔 | 传入有订单的测试顾客手机号得到 13 笔，再用空串得到 0 笔。按下单时间、订单 ID 倒序核对 |

Q08 按题意查全部支付记录，Q02 只查时间段内结算的订单。两项笔数不能直接相减当作退款笔数。

## 二、把订单整理成模型能用的数据

我先查了演示库，发现 90 天里只有 10 个商品日有销量，前 72 天全是零。第一次用它训练时六款商品都预测为 0。检查了日期和订单状态之后，我把这组数据留下来验证查询，再用固定种子生成一组带工作日、周末和节日差异的订单。两组分别导出，时间边界相同。具体字段和运行命令见[数据说明](dataset-notes.md)。

[生成历史](../../tools/build_week15_dataset.py) → [按日汇总和补零](../../sql/stage4/feature_dataset.sql) → [核对 CSV](../../tools/b_sales_export.py) → [A 的训练程序](../../tools/train_predict.py) → [C 的写回](../../sql/stage4/32_prediction_writeback.sql) → [补货与反馈](../../sql/stage4/33_restock_transaction.sql)

## 三、检查预测值和补货量

我把测试天数设成 18 天。对每种商品，按目标日期往前取一天、两天、三天和前七天平均销量，再用模型输出的系数复算每一天的结果，逐项检查实际销量、预测值、MAE 和 RMSE。两组数据各核对 108 条测试记录。[模拟数据的模型输出](../../result/stage4/dataset/b-model.json)中保存了系数和每日误差计算所需数据，[演示库的模型输出](../../result/stage4/b-settled/b-model.json)单独保存。

| 商品 | 模拟次日预测值，显示到三位小数 | 向上取整 | 测试 MAE |
| --- | ---: | ---: | ---: |
| 香辣鸡腿堡 | 17.641 | 18 | 5.978 |
| 劲脆鸡腿堡 | 15.915 | 16 | 4.496 |
| 薯条（中） | 16.516 | 17 | 4.508 |
| 可乐（中） | 12.853 | 13 | 4.496 |
| 双人分享餐 | 7.971 | 8 | 2.770 |
| 鲜蔬沙拉 | 7.051 | 8 | 3.429 |

以鸡腿肉为例，两种汉堡各需要一片，一份套餐需要两片，合计 18 + 16 + 8 × 2 = 50 片。联调库安全线 40 片，可售 40 片，建议补 50 + 40 − 40 = 50 片。实际入库后现有量从 40 变成 90。薯条补了 2550 克，从 1000 变成 3550 克。另外四种原料库存足够，只有 SKIPPED 反馈。

[追溯表](../../result/stage4/dataset/b-trace.csv)每行是一种商品对一种原料的贡献。按原料求和时加 contribution，demand_qty 和 actual_qty 属于整批原料，在多行里重复，不能再累加。这里采用实验库的种子库存，未同步演示库的库存。模拟数据只用于课程实验。

## 四、故意让收货失败

[联调程序](../../tools/b_stage4_check.py)在全新库里写入两次成功预测，随后只给三天历史。第三次训练因数据不足登记 FAILED，明细为零。查询最新成功预测仍返回第二批。之后分别用错误日期、不完整商品集合、事务提交前注入异常、同一原料重复收货测试拒绝路径。

最关键的一次是在写入 RECEIVED 反馈时由临时触发器抛出 54709。此时采购和库存更新已经执行。我把异常前后的库存、采购单、采购明细、库存流水、补货建议逐行对比，五张表都一样，未结束事务数为零，回滚后还有一条 FAILED 反馈。移除临时触发器后重试成功。四次失败都有独立记录，见[联调日志](../../result/stage4/dataset/b-integration.txt)。在另一份已部署 v1.3 的实验库上也跑了[第三阶段回归](../../result/stage4/dataset/b-stage3-regression.txt)。

在本机 SSMS 选择 KFC_B4_HANDOFF 后，可以直接执行以下只读查询。

```sql
SELECT run_id,dataset_version,train_start,train_end,prediction_date,status,failure_reason
FROM dbo.prediction_run ORDER BY run_id;

SELECT run_id,product_id,raw_qty,predicted_qty,rounded_qty
FROM dbo.prediction_result ORDER BY run_id,product_id;

SELECT f.feedback_id,f.run_id,f.ingredient_id,f.status,f.reason,f.suggested_qty,
       f.actual_qty,f.before_qty,f.after_qty,f.purchase_order_id,m.on_hand_delta
FROM dbo.ReplenishmentFeedback f LEFT JOIN dbo.InventoryMovement m
  ON m.reference_type='PURCHASE_ORDER' AND m.reference_id=f.purchase_order_id
 AND m.ingredient_id=f.ingredient_id AND m.movement_type='RECEIPT'
ORDER BY f.feedback_id;
```

## 五、个人课程总结

刚开始写订单表时，我觉得能把一笔订单从下单走到取餐就差不多了。后来做库存和报表，才发现同一个状态会影响好几个地方。比如已付款的订单取消了，退款统计里要留下这笔钱，日销量里又得排除它。到最后做预测的时候，套餐子项要是多算一次，连第二天要补多少鸡腿肉都会跟着错。这学期对我帮助最大的是拿一笔订单，从明细一路查到库存流水，再故意让它在中间失败一次。这样检查比只看网页提示更容易发现问题。建议以后课程前几周就给一小组包含退款、跨日完成、套餐和零销量的固定样例，让各组每个阶段都用同一批数据对账。
