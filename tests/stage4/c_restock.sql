-- 一次性 v1.3 种子库，保留已提交反馈供检查。独立于模型输出。
SET NOCOUNT ON;
DECLARE @day date='20300101',@run bigint,@pass int=0;
IF EXISTS(SELECT 1 FROM dbo.prediction_run WHERE prediction_date=@day)
    THROW 54690,N'Use a fresh fixture.',1;
EXEC dbo.sp_write_prediction @day,'20291001','20291231','fixture','LR','1',2,
    N'[{"product_id":1,"raw_qty":1.2},{"product_id":5,"raw_qty":0.5}]',NULL,@run OUTPUT;
EXEC dbo.sp_write_prediction @day,'20291001','20291231','fixture','LR','2',0,NULL,N'training failed';
BEGIN TRY
    EXEC dbo.sp_replay_prediction_receipt '20300102',1,N'[1,5]';
    THROW 54691,N'Expired prediction accepted.',1;
END TRY
BEGIN CATCH
    IF ERROR_NUMBER()<>54604 OR ERROR_MESSAGE()<>N'No successful prediction for requested date.' THROW;
    SET @pass+=1;
END CATCH;
BEGIN TRY
    EXEC dbo.sp_replay_prediction_receipt @day,1,N'[1,5,6]';
    THROW 54691,N'Missing product accepted.',1;
END TRY
BEGIN CATCH
    IF ERROR_NUMBER()<>54605 OR ERROR_MESSAGE()<>N'Incomplete or mixed prediction batch.' THROW;
    SET @pass+=1;
END CATCH;
-- 新成功批次仍可能引用旧库存。使用另一个日期隔离此检查。
EXEC dbo.sp_write_prediction '20300103','20291001','20291231','fixture','LR','1',2,
    N'[{"product_id":1,"raw_qty":1.2},{"product_id":5,"raw_qty":0.5}]';
DECLARE @orders int=(SELECT COUNT(*) FROM dbo.PurchaseOrder),
    @suggestions int=(SELECT COUNT(*) FROM dbo.ReplenishmentSuggestion),
    @moves int=(SELECT COUNT(*) FROM dbo.InventoryMovement),
    @audit int=(SELECT COUNT(*) FROM dbo.InventoryAudit),
    @logs int=(SELECT COUNT(*) FROM dbo.AuditLog);
EXEC dbo.sp_replay_prediction_receipt @day,2,N'[1,5]';
IF NOT EXISTS(SELECT 1 FROM dbo.ReplenishmentFeedback WHERE run_id=@run AND ingredient_id=2
    AND status='SKIPPED' AND suggested_qty=0 AND actual_qty=0 AND before_qty=after_qty)
    OR (SELECT COUNT(*) FROM dbo.PurchaseOrder)<>@orders THROW 54692,N'Zero suggestion mismatch.',1;
SET @pass+=1;
EXEC(N'CREATE TRIGGER dbo.c_fail_feedback ON dbo.ReplenishmentFeedback AFTER INSERT AS
    IF EXISTS(SELECT 1 FROM inserted WHERE status=''RECEIVED'') THROW 54689,N''Injected after receipt.'',1;');
BEGIN TRY
    EXEC dbo.sp_replay_prediction_receipt @day,1,N'[1,5]';
    THROW 54691,N'Injected failure ignored.',1;
END TRY
BEGIN CATCH
    IF ERROR_NUMBER()<>54689 OR ERROR_MESSAGE()<>N'Injected after receipt.' THROW;
END CATCH;
DROP TRIGGER dbo.c_fail_feedback;
IF (SELECT COUNT(*) FROM dbo.PurchaseOrder)<>@orders OR (SELECT COUNT(*) FROM dbo.InventoryMovement)<>@moves
    OR (SELECT COUNT(*) FROM dbo.InventoryAudit)<>@audit OR (SELECT COUNT(*) FROM dbo.AuditLog)<>@logs
    OR (SELECT COUNT(*) FROM dbo.ReplenishmentSuggestion)<>@suggestions
    OR (SELECT on_hand_qty FROM dbo.Inventory WHERE ingredient_id=1)<>40
    OR NOT EXISTS(SELECT 1 FROM dbo.ReplenishmentFeedback WHERE run_id=@run AND status='FAILED'
        AND actual_qty=0 AND reason=N'Injected after receipt.')
    THROW 54693,N'Rollback or failure feedback mismatch.',1;
SET @pass+=1;
EXEC dbo.sp_replay_prediction_receipt @day,1,N'[1,5]';
IF NOT EXISTS(SELECT 1 FROM dbo.ReplenishmentFeedback f
    JOIN dbo.PurchaseOrder o ON o.purchase_order_id=f.purchase_order_id
    JOIN dbo.InventoryMovement m ON m.reference_id=o.purchase_order_id AND m.reference_type='PURCHASE_ORDER'
    JOIN dbo.Inventory i ON i.ingredient_id=f.ingredient_id
    WHERE f.run_id=@run AND f.status='RECEIVED' AND f.suggested_qty=4 AND f.actual_qty=4
        AND f.before_qty=40 AND f.after_qty=44 AND i.on_hand_qty=44 AND o.purchase_status='CLOSED'
        AND m.ingredient_id=1 AND m.movement_type='RECEIPT' AND m.on_hand_delta=4 AND m.locked_delta=0)
    OR NOT EXISTS(SELECT 1 FROM dbo.InventoryAudit WHERE ingredient_id=1 AND before_on_hand=40 AND after_on_hand=44)
    OR (SELECT COUNT(*) FROM dbo.AuditLog)<=@logs THROW 54694,N'Receipt trace mismatch.',1;
SET @pass+=1;
BEGIN TRY
    EXEC dbo.sp_replay_prediction_receipt @day,1,N'[1,5]';
    THROW 54691,N'Duplicate accepted.',1;
END TRY
BEGIN CATCH
    IF ERROR_NUMBER()<>54608 OR ERROR_MESSAGE()<>N'Prediction already received.' THROW;
    SET @pass+=1;
END CATCH;
EXEC dbo.sp_write_prediction @day,'20291001','20291231','fixture','LR','3',1,N'[{"product_id":1,"raw_qty":1}]';
BEGIN TRY
    EXEC dbo.sp_replay_prediction_receipt @day,1,N'[1,5]';
    THROW 54691,N'Mixed runs accepted.',1;
END TRY
BEGIN CATCH
    IF ERROR_NUMBER()<>54605 OR ERROR_MESSAGE()<>N'Incomplete or mixed prediction batch.' THROW;
    SET @pass+=1;
END CATCH;
BEGIN TRY
    EXEC dbo.sp_replay_prediction_receipt '20300103',1,N'[1,5]';
    THROW 54691,N'Stale stock accepted.',1;
END TRY
BEGIN CATCH
    IF ERROR_NUMBER()<>54609 OR ERROR_MESSAGE()<>N'Stock or ingredient changed. Refresh prediction.' THROW;
    SET @pass+=1;
END CATCH;
IF (SELECT COUNT(*) FROM dbo.ReplenishmentFeedback WHERE status='FAILED' AND prediction_date>=@day)<>6
    OR (SELECT COUNT(*) FROM dbo.PurchaseOrder)<>@orders+1
    OR (SELECT COUNT(*) FROM dbo.InventoryMovement)<>@moves+1
    THROW 54695,N'Feedback or ledger count mismatch.',1;
SET @pass+=1;
DECLARE @msg nvarchar(100)=CONCAT('RESULT: pass=',@pass,' fail=0');
PRINT @msg;
GO
