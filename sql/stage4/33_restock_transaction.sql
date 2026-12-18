:on error exit
USE KFC_DB;
GO
SET NOCOUNT ON;
SET XACT_ABORT ON;
SET ANSI_NULLS ON;
SET QUOTED_IDENTIFIER ON;
BEGIN TRANSACTION;
IF NOT EXISTS(SELECT 1 FROM dbo.SchemaVersion WHERE version_code='v1.2')
    OR EXISTS(SELECT 1 FROM dbo.SchemaVersion WHERE version_code='v1.3')
    THROW 54600,N'Expected v1.2 without v1.3.',1;

CREATE TABLE dbo.ReplenishmentFeedback(
    feedback_id bigint IDENTITY PRIMARY KEY,
    executed_at datetime2(7) NOT NULL DEFAULT SYSDATETIME(),
    prediction_date date NOT NULL,
    ingredient_id bigint NOT NULL,
    product_scope nvarchar(max) NOT NULL,
    run_id bigint NULL REFERENCES dbo.prediction_run,
    purchase_order_id bigint NULL REFERENCES dbo.PurchaseOrder,
    suggested_qty decimal(31,3) NULL,
    actual_qty decimal(12,3) NOT NULL,
    before_qty decimal(12,3) NULL,
    after_qty decimal(12,3) NULL,
    status varchar(10) NOT NULL,
    reason nvarchar(2048) NOT NULL,
    CHECK ((status='RECEIVED' AND run_id IS NOT NULL AND purchase_order_id IS NOT NULL
        AND actual_qty>0 AND actual_qty=suggested_qty AND after_qty=before_qty+actual_qty)
        OR (status IN ('FAILED','SKIPPED') AND actual_qty=0 AND purchase_order_id IS NULL))
);
CREATE UNIQUE INDEX UX_feedback_receipt ON dbo.ReplenishmentFeedback(run_id,ingredient_id)
    WHERE status='RECEIVED';
GO
-- 教学回放，沿用 25c 两个测试身份。仅管理员执行，不给员工或模型角色代审批权限。
CREATE PROCEDURE dbo.sp_replay_prediction_receipt
    @day date, @ingredient bigint, @products nvarchar(max)
AS
BEGIN
    SET NOCOUNT ON;
    IF @@TRANCOUNT<>0 OR (@@OPTIONS & 2)=2 THROW 54601,N'Autocommit required.',1;
    IF @day IS NULL OR @ingredient IS NULL OR @products IS NULL THROW 54602,N'Missing request fields.',1;
    SET XACT_ABORT ON;
    SET TRANSACTION ISOLATION LEVEL SERIALIZABLE;
    DECLARE @run bigint,@min_run bigint,@count int,@shift bigint,@store bigint,
        @qty decimal(31,3),@before decimal(12,3),@after decimal(12,3),@actual decimal(12,3),
        @sid bigint,@po bigint,@imp bit=0,@reason nvarchar(2048);
    BEGIN TRY
        BEGIN TRANSACTION;
        IF ISJSON(@products,ARRAY)<>1 THROW 54603,N'Invalid product scope.',1;
        SELECT TRY_CONVERT(bigint,value) AS id INTO #scope FROM OPENJSON(@products);
        SELECT @count=COUNT(*) FROM #scope;
        IF @count=0 OR @count<>(SELECT COUNT(DISTINCT id) FROM #scope)
            THROW 54603,N'Invalid product scope.',1;
        SELECT @run=MAX(l.run_id),@min_run=MIN(l.run_id)
        FROM #scope s JOIN dbo.v_latest_prediction l ON l.product_id=s.id AND l.prediction_date=@day;
        IF @run IS NULL THROW 54604,N'No successful prediction for requested date.',1;
        IF @run<>@min_run OR (SELECT COUNT(*) FROM dbo.prediction_result WHERE run_id=@run)<>@count
            OR EXISTS(SELECT id FROM #scope EXCEPT SELECT product_id FROM dbo.prediction_result WHERE run_id=@run)
            THROW 54605,N'Incomplete or mixed prediction batch.',1;
        IF EXISTS(SELECT 1 FROM #scope s JOIN dbo.Product p ON p.product_id=s.id WHERE p.status<>'ACTIVE')
            OR EXISTS(SELECT id FROM #scope EXCEPT SELECT product_id FROM dbo.prediction_usage WHERE run_id=@run)
            THROW 54606,N'Inactive product or missing usage.',1;

        -- 配方或启用状态变化时拒绝沿用旧需求。
        IF EXISTS(
            SELECT 1 FROM (
                SELECT b.sale_product_id,b.ingredient_id,SUM(b.qty_per_sale) AS qty
                FROM dbo.v_product_bom_detail b JOIN #scope s ON s.id=b.sale_product_id
                GROUP BY b.sale_product_id,b.ingredient_id
            ) live FULL JOIN (SELECT * FROM dbo.prediction_usage WHERE run_id=@run) u
                ON live.sale_product_id=u.product_id AND live.ingredient_id=u.ingredient_id
            WHERE live.qty IS NULL OR u.qty_per_sale IS NULL OR live.qty<>u.qty_per_sale)
            THROW 54612,N'Recipe changed. Refresh prediction.',1;
        SELECT @qty=suggested_qty FROM dbo.prediction_suggestion
        WHERE run_id=@run AND ingredient_id=@ingredient;
        IF @qty IS NULL OR @qty<0 OR @qty>999999999.999 OR NOT EXISTS(
            SELECT 1 FROM dbo.prediction_usage u JOIN dbo.prediction_result p
              ON p.run_id=u.run_id AND p.product_id=u.product_id
            JOIN dbo.prediction_suggestion a ON a.run_id=u.run_id AND a.ingredient_id=u.ingredient_id
            WHERE u.run_id=@run AND u.ingredient_id=@ingredient
            GROUP BY a.demand_qty HAVING SUM(p.rounded_qty*u.qty_per_sale)=a.demand_qty)
            THROW 54607,N'Invalid ingredient suggestion.',1;
        IF EXISTS(SELECT 1 FROM dbo.ReplenishmentFeedback WITH(UPDLOCK)
            WHERE run_id=@run AND ingredient_id=@ingredient AND status='RECEIVED')
            THROW 54608,N'Prediction already received.',1;
        SELECT @before=i.on_hand_qty FROM dbo.Inventory i WITH(UPDLOCK)
        JOIN dbo.Ingredient g ON g.ingredient_id=i.ingredient_id
        JOIN dbo.prediction_suggestion a ON a.ingredient_id=g.ingredient_id AND a.run_id=@run
        WHERE i.ingredient_id=@ingredient AND g.status='ACTIVE' AND g.unit_name=a.unit_name
            AND g.safety_stock_qty=a.safety_stock_qty AND i.on_hand_qty-i.locked_qty=a.available_qty;
        IF @before IS NULL THROW 54609,N'Stock or ingredient changed. Refresh prediction.',1;
        SET @actual=@qty;
        SET @after=@before;
        IF @actual>0
        BEGIN
            SELECT @shift=employee_id FROM dbo.EmployeeAccount WHERE database_user_name=N'test_shift_manager' AND status='ACTIVE';
            SELECT @store=employee_id FROM dbo.EmployeeAccount WHERE database_user_name=N'test_store_manager' AND status='ACTIVE';
            IF @shift IS NULL OR @store IS NULL THROW 54610,N'Missing replay employees.',1;
            EXECUTE AS USER=N'test_shift_manager';
            SET @imp=1;
            EXEC dbo.sp_create_replenishment_suggestion @ingredient_id=@ingredient,@suggested_qty=@actual,@employee_id=@shift;
            REVERT;
            SET @imp=0;
            SELECT @sid=replenishment_suggestion_id FROM dbo.ReplenishmentSuggestion
            WHERE ingredient_id=@ingredient AND suggestion_status='PENDING';
            EXECUTE AS USER=N'test_shift_manager';
            SET @imp=1;
            EXEC dbo.sp_submit_replenishment_suggestion @suggestion_id=@sid,@employee_id=@shift;
            REVERT;
            SET @imp=0;
            EXECUTE AS USER=N'test_store_manager';
            SET @imp=1;
            EXEC dbo.sp_approve_replenishment_suggestion @suggestion_id=@sid,@manager_employee_id=@store;
            REVERT;
            SET @imp=0;
            SELECT @po=purchase_order_id FROM dbo.PurchaseOrder WHERE replenishment_suggestion_id=@sid;
            EXECUTE AS USER=N'test_shift_manager';
            SET @imp=1;
            EXEC dbo.sp_receive_inventory @purchase_order_id=@po,@employee_id=@shift,@received_qty=@actual;
            REVERT;
            SET @imp=0;
            SELECT @after=on_hand_qty FROM dbo.Inventory WHERE ingredient_id=@ingredient;
            IF @after<>@before+@actual OR NOT EXISTS(SELECT 1 FROM dbo.PurchaseOrder
                WHERE purchase_order_id=@po AND purchase_status='CLOSED')
                THROW 54611,N'Receipt verification failed.',1;
        END;
        INSERT dbo.ReplenishmentFeedback(prediction_date,ingredient_id,product_scope,run_id,purchase_order_id,
            suggested_qty,actual_qty,before_qty,after_qty,status,reason)
        VALUES(@day,@ingredient,@products,@run,@po,@qty,@actual,@before,@after,
            IIF(@actual=0,'SKIPPED','RECEIVED'),IIF(@actual=0,N'库存充足',N'按预测建议全量收货'));
        COMMIT;
    END TRY
    BEGIN CATCH
        SET @reason=ERROR_MESSAGE();
        IF XACT_STATE()<>0 ROLLBACK;
        IF @imp=1 REVERT;
        INSERT dbo.ReplenishmentFeedback(prediction_date,ingredient_id,product_scope,run_id,
            suggested_qty,actual_qty,before_qty,after_qty,status,reason)
        VALUES(@day,@ingredient,@products,@run,@qty,0,@before,@before,'FAILED',@reason);
        THROW;
    END CATCH;
END;
GO
INSERT dbo.SchemaVersion(version_code,object_digest,batch_id,applied_at,note)
SELECT 'v1.3',dbo.fn_stage2_schema_digest(),batch_id,SYSDATETIME(),N'Week 17 prediction receipt'
FROM dbo.SchemaVersion WHERE version_code='v1.2';
COMMIT;
PRINT N'RESULT: pass=1 fail=0 (v1.3)';
GO
