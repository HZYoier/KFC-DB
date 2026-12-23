# 第 16 周预测写回接口（成员 C）

2026-12-16，供 A 接入、B 复核。教学版本 v3.0，数据库增量 v1.2。2026-12-23 已按 B 的模拟历史从数据库训练至收货，见[联调验收](../../result/stage4/c-receipt/live-replay.md)。复跑见[验证记录](../../result/stage4/c-prediction/README.md)。

## 部署与调用

停写后从仓库根目录在已提交 v1.1 的库上先执行 B 的 `sql/stage4/30b_daily_sales.sql`，再执行一次 `sql/stage4/run_stage4.sql`。31 建表，32 建视图、过程和独立数据库角色 `prediction_writer`，同一事务写版本。该角色可执行写回和读取预测数据，无基表写授权。部署不创建登录、不绑定账号、不修改员工角色。v1.2 后执行 33 升至 v1.3。B 的 feature_dataset.sql 发布数据时授予该角色 Stage4DailySales 的 SELECT，模型账号不能直接回放采购。

A 使用专用连接，pyodbc 设 `autocommit=True`，按下列顺序绑定参数，读取返回的 run_id、status、failure_reason。

```sql
EXEC dbo.sp_write_prediction
    @prediction_date='20261216', @train_start='20260917', @train_end='20261215',
    @dataset_version=N'fixture', @model_name=N'LinearRegression', @model_version=N'1',
    @expected_count=2,
    @results=N'[{"product_id":1,"raw_qty":1.2},{"product_id":5,"raw_qty":0.5}]';
```

- 预测日取最新历史日的次日。训练起止日为实际拟合范围。版本和模型名各限 128 字符。商品数从预定范围独立取得，调用方还须核对商品 ID 集合。JSON 每商品一次，原值为有限数值，入库精度 decimal(19,9)，A 按同一精度对账。
- 训练失败也调用此入口，保留运行元数据，传 0、NULL 和非空的第九参数 @failure_reason（脱敏，最多 2048 字符）。写回校验或入库异常会回滚明细、记录 FAILED 并重新抛错，不要再次补记。连接失败、外层事务或缺必填元数据等未能登记的情况由调用方记录。
- 每次调用先登记 FAILED 占位，成功时与结果一起改为 SUCCESS。运行中或意外中断会看到 Write interrupted，统计失败前应确认任务已结束。run_time 为数据库收到调用的本地时间。

## 如何核算

商品结果保留 raw_qty，predicted_qty 取非负值，rounded_qty 向上取整为件。按 v_product_bom_detail 展开单品和套餐，prediction_usage 保存每件用量。按原料汇总后用 Ingredient 安全线和 v_inventory_available 可售量计算，锁定量不能再次使用。A 可按下式独立复算，B 核对商品范围、版本、训练边界和测试集实际值。

```sql
SELECT r.prediction_date, r.dataset_version, s.run_id, s.ingredient_id, s.unit_name,
       SUM(p.rounded_qty * u.qty_per_sale) AS checked_demand,
       s.demand_qty, s.safety_stock_qty, s.available_qty, s.suggested_qty
FROM dbo.prediction_run r
JOIN dbo.prediction_result p ON p.run_id=r.run_id
JOIN dbo.prediction_usage u ON u.run_id=p.run_id AND u.product_id=p.product_id
JOIN dbo.prediction_suggestion s ON s.run_id=u.run_id AND s.ingredient_id=u.ingredient_id
WHERE r.status='SUCCESS' AND r.run_id=1
GROUP BY r.prediction_date,r.dataset_version,s.run_id,s.ingredient_id,s.unit_name,
         s.demand_qty,s.safety_stock_qty,s.available_qty,s.suggested_qty;
```

建议量 = max(0, 汇总需求 + 安全线 − 可售量)。商品 1 和 5 分别取整为 2 件和 1 件，原料 1 需求为 2×1 + 1×2 = 4 片，建议 4 + 40 − 40 = 4 片。原料 2 同样需要 4 片，可售 398 片，建议为零。建议随原料存储，不能按商品重复累计。

按预测日筛选 v_latest_prediction，每商品取成功记录中最大的 run_id。第 17 周使用建议前须核对目标日期、商品覆盖和同批次范围，跨批次不可直接相加。v1.3 的 [33 回放入口](../../result/stage4/c-receipt/README.md) 拒绝过期、缺失和混批结果，沿用现有审批与收货过程。
