-- 第 17 周只读回放。连接已跑完收货的 v1.3 实验库，按目标预测日查询。
-- sqlcmd -v PredictionDate=20261209。不会发起采购或重新收货。
SET NOCOUNT ON;
DECLARE @day date=TRY_CONVERT(date,N'$(PredictionDate)',112);
IF @day IS NULL THROW 54970,N'Invalid prediction date.',1;
IF NOT EXISTS(SELECT 1 FROM dbo.ReplenishmentFeedback WHERE prediction_date=@day)
    THROW 54971,N'No feedback for requested date.',1;

-- 1. 保留失败运行，不能用最后一个 run_id 代替实际选中的批次。
SELECT run_id,run_time,prediction_date,train_start,train_end,dataset_version,
       model_name,model_version,status,failure_reason
FROM dbo.prediction_run WHERE prediction_date=@day ORDER BY run_id;

-- 2. 一行表示一种商品对一种原料的贡献。使用写回时的配方快照。
SELECT p.run_id,p.product_id,p.raw_qty,p.predicted_qty,p.rounded_qty,
       u.ingredient_id,s.unit_name,u.qty_per_sale,p.rounded_qty*u.qty_per_sale AS contribution
FROM dbo.prediction_run r
JOIN dbo.prediction_result p ON p.run_id=r.run_id
JOIN dbo.prediction_usage u ON u.run_id=p.run_id AND u.product_id=p.product_id
JOIN dbo.prediction_suggestion s ON s.run_id=u.run_id AND s.ingredient_id=u.ingredient_id
WHERE r.prediction_date=@day AND r.status='SUCCESS'
ORDER BY p.run_id,u.ingredient_id,p.product_id;

-- 3. 一行一次尝试。先汇总流水，再关联采购和反馈，保留无匹配预测的拒绝记录。
DECLARE @attempts TABLE(
    feedback_id bigint PRIMARY KEY, executed_at datetime2(7), run_id bigint, prediction_date date,
    product_scope nvarchar(max), ingredient_id bigint, unit_name nvarchar(50),
    demand_qty decimal(28,3), safety_stock_qty decimal(12,3), available_qty decimal(12,3),
    suggested_qty decimal(31,3), actual_qty decimal(12,3), before_qty decimal(12,3),
    after_qty decimal(12,3), status varchar(10), reason nvarchar(2048),
    replenishment_suggestion_id bigint, purchase_order_id bigint, purchase_status varchar(20),
    receipt_delta decimal(38,3), verified bit
);
INSERT @attempts
SELECT f.feedback_id,f.executed_at,f.run_id,f.prediction_date,f.product_scope,f.ingredient_id,
       s.unit_name,s.demand_qty,s.safety_stock_qty,s.available_qty,f.suggested_qty,
       f.actual_qty,f.before_qty,f.after_qty,f.status,f.reason,
       o.replenishment_suggestion_id,f.purchase_order_id,o.purchase_status,m.delta,
       CASE WHEN f.status='FAILED' AND f.actual_qty=0 AND f.purchase_order_id IS NULL
                  AND NULLIF(TRIM(f.reason),N'') IS NOT NULL THEN 1
            WHEN r.status='SUCCESS' AND r.prediction_date=f.prediction_date
                 AND f.suggested_qty=s.suggested_qty AND f.after_qty=f.before_qty+f.actual_qty
                 AND ((f.status='SKIPPED' AND f.suggested_qty=0 AND f.actual_qty=0 AND f.purchase_order_id IS NULL)
                   OR (f.status='RECEIVED' AND o.purchase_status='CLOSED' AND f.actual_qty>0
                       AND d.ordered_qty=f.suggested_qty AND d.received_qty=f.actual_qty
                       AND m.delta=f.actual_qty AND m.locked=0)) THEN 1 ELSE 0 END
FROM dbo.ReplenishmentFeedback f
LEFT JOIN dbo.prediction_run r ON r.run_id=f.run_id
LEFT JOIN dbo.prediction_suggestion s ON s.run_id=f.run_id AND s.ingredient_id=f.ingredient_id
LEFT JOIN dbo.PurchaseOrder o ON o.purchase_order_id=f.purchase_order_id
LEFT JOIN dbo.PurchaseOrderItem d ON d.purchase_order_id=o.purchase_order_id AND d.ingredient_id=f.ingredient_id
OUTER APPLY (
    SELECT SUM(on_hand_delta) AS delta,SUM(locked_delta) AS locked
    FROM dbo.InventoryMovement WHERE reference_type='PURCHASE_ORDER' AND reference_id=o.purchase_order_id
        AND ingredient_id=f.ingredient_id AND movement_type='RECEIPT'
) m
WHERE f.prediction_date=@day;
SELECT * FROM @attempts ORDER BY feedback_id;
IF EXISTS(SELECT 1 FROM @attempts WHERE verified=0)
    THROW 54972,N'Feedback and receipt do not reconcile.',1;
DECLARE @n int=(SELECT COUNT(*) FROM @attempts);
DECLARE @msg nvarchar(80)=CONCAT('RESULT: pass=',@n,' fail=0');
PRINT @msg;
GO
