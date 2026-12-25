-- Optional UI extension for a v1.3 teaching copy. Read only via ownership chaining.
CREATE OR ALTER PROCEDURE dbo.sp_manager_forecast
AS
BEGIN
 SET NOCOUNT ON;
 DECLARE @run bigint;
 SELECT TOP (1) @run=run_id FROM dbo.prediction_run
 WHERE status='SUCCESS' AND failure_reason IS NULL ORDER BY run_id DESC;
 SELECT run_id, prediction_date, dataset_version, status, train_start, train_end
 FROM dbo.prediction_run ORDER BY run_id DESC;
 SELECT s.sale_date,s.product_id,s.product_name,s.sold_qty,s.split
 FROM dbo.Stage4DailySales s JOIN dbo.prediction_run r ON r.dataset_version=s.dataset_version
 WHERE r.run_id=@run ORDER BY s.sale_date,s.product_id;
 SELECT p.product_id,g.product_name,p.raw_qty,p.rounded_qty
 FROM dbo.prediction_result p JOIN dbo.Product g ON p.product_id=g.product_id
 WHERE p.run_id=@run ORDER BY p.product_id;
 SELECT s.ingredient_id,i.ingredient_name,s.unit_name,s.demand_qty,s.safety_stock_qty,s.available_qty,
        s.suggested_qty,f.actual_qty,f.before_qty,f.after_qty,f.purchase_order_id,f.status
 FROM dbo.prediction_suggestion s JOIN dbo.Ingredient i ON i.ingredient_id=s.ingredient_id
 OUTER APPLY (
     SELECT TOP (1) k.actual_qty,k.before_qty,k.after_qty,k.purchase_order_id,k.status
     FROM dbo.ReplenishmentFeedback k
     WHERE k.run_id=s.run_id AND k.ingredient_id=s.ingredient_id
       AND k.status IN ('RECEIVED','SKIPPED')
     ORDER BY CASE WHEN k.status='RECEIVED' THEN 0 ELSE 1 END,k.feedback_id DESC
 ) f
 WHERE s.run_id=@run ORDER BY s.ingredient_id;
 SELECT u.product_id,u.ingredient_id,p.rounded_qty*u.qty_per_sale AS contribution
 FROM dbo.prediction_usage u JOIN dbo.prediction_result p ON p.run_id=u.run_id AND p.product_id=u.product_id
 WHERE u.run_id=@run;
 SELECT TOP(30) feedback_id,run_id,ingredient_id,status,actual_qty,executed_at,reason FROM dbo.ReplenishmentFeedback
 ORDER BY feedback_id DESC;
END;
GO
GRANT EXECUTE ON dbo.sp_manager_forecast TO role_store_manager;
GO
