-- C 域第 14 周口径对照。只在按正式入口新建的 v1.1 一次性库执行。
-- 夹具和业务过程都在同一事务中回滚。
:on error exit
SET NOCOUNT ON;
SET XACT_ABORT ON;

IF DB_NAME() = N'master' OR OBJECT_ID(N'dbo.SchemaVersion', N'U') IS NULL
    THROW 54980, N'C NL2SQL: select a disposable KFC database.', 1;
IF NOT EXISTS (SELECT 1 FROM dbo.SchemaVersion WHERE version_code = N'v1.1')
    THROW 54980, N'C NL2SQL: a v1.1 baseline is required.', 1;

DECLARE @shift BIGINT = (SELECT employee_id FROM dbo.EmployeeAccount
    WHERE database_user_name = N'test_shift_manager' AND status = 'ACTIVE');
DECLARE @manager BIGINT = (SELECT employee_id FROM dbo.EmployeeAccount
    WHERE database_user_name = N'test_store_manager' AND status = 'ACTIVE');
DECLARE @closed BIGINT = (SELECT MIN(purchase_order_id) FROM dbo.PurchaseOrder
    WHERE purchase_status = 'CLOSED');
IF @shift IS NULL OR @manager IS NULL OR @closed IS NULL
    THROW 54980, N'C NL2SQL: seed employees or closed purchase order missing.', 1;

DECLARE @locked BIGINT, @equal BIGINT, @missing BIGINT, @receipt BIGINT;
DECLARE @submitted BIGINT, @approved BIGINT, @purchase BIGINT;
DECLARE @impersonating BIT = 0, @pass INT = 0;

BEGIN TRANSACTION;
BEGIN TRY
    INSERT dbo.Ingredient (ingredient_name, unit_name, safety_stock_qty, status)
    VALUES (N'C-NL2SQL-locked', N'kg', 10, 'ACTIVE'),
           (N'C-NL2SQL-equal', N'kg', 10, 'ACTIVE'),
           (N'C-NL2SQL-missing', N'kg', 10, 'ACTIVE'),
           (N'C-NL2SQL-receipt', N'kg', 0, 'ACTIVE');

    SELECT @locked = ingredient_id FROM dbo.Ingredient WHERE ingredient_name = N'C-NL2SQL-locked';
    SELECT @equal = ingredient_id FROM dbo.Ingredient WHERE ingredient_name = N'C-NL2SQL-equal';
    SELECT @missing = ingredient_id FROM dbo.Ingredient WHERE ingredient_name = N'C-NL2SQL-missing';
    SELECT @receipt = ingredient_id FROM dbo.Ingredient WHERE ingredient_name = N'C-NL2SQL-receipt';

    -- 前两行是 Q11 的库存快照。Q14 的账本核对使用独立的收货原料。
    INSERT dbo.Inventory (ingredient_id, on_hand_qty, locked_qty, updated_at)
    VALUES (@locked, 12, 5, SYSDATETIME()),
           (@equal, 10, 0, SYSDATETIME()),
           (@receipt, 100, 0, SYSDATETIME());

    EXECUTE AS USER = N'test_shift_manager'; SET @impersonating = 1;
    EXEC dbo.sp_create_replenishment_suggestion @locked, 3, @shift;
    EXEC dbo.sp_create_replenishment_suggestion @equal, 5, @shift;
    EXEC dbo.sp_create_replenishment_suggestion @receipt, 10, @shift;
    REVERT; SET @impersonating = 0;

    SELECT @submitted = replenishment_suggestion_id FROM dbo.ReplenishmentSuggestion
    WHERE ingredient_id = @equal;
    SELECT @approved = replenishment_suggestion_id FROM dbo.ReplenishmentSuggestion
    WHERE ingredient_id = @receipt;
    EXECUTE AS USER = N'test_shift_manager'; SET @impersonating = 1;
    EXEC dbo.sp_submit_replenishment_suggestion @submitted, @shift;
    EXEC dbo.sp_submit_replenishment_suggestion @approved, @shift;
    REVERT; SET @impersonating = 0;

    EXECUTE AS USER = N'test_store_manager'; SET @impersonating = 1;
    EXEC dbo.sp_approve_replenishment_suggestion @approved, @manager;
    REVERT; SET @impersonating = 0;
    SELECT @purchase = purchase_order_id FROM dbo.PurchaseOrder
    WHERE replenishment_suggestion_id = @approved;

    EXECUTE AS USER = N'test_shift_manager'; SET @impersonating = 1;
    EXEC dbo.sp_receive_inventory @purchase, @shift, 1;
    EXEC dbo.sp_receive_inventory @purchase, @shift, 3;
    REVERT; SET @impersonating = 0;
    PRINT N'FIXTURE: ready';

    -- Q11 保留可售量口径，单独对照现有量口径的低库存标记。
    SELECT ingredient_id, available_qty, safety_stock_qty - available_qty AS shortage
    INTO #q11
    FROM dbo.v_inventory_available
    WHERE ingredient_id IN (@locked, @equal, @missing) AND available_qty < safety_stock_qty;

    IF (SELECT COUNT(*) FROM #q11) <> 2
       OR NOT EXISTS (SELECT 1 FROM #q11 WHERE ingredient_id = @locked AND available_qty = 7 AND shortage = 3)
       OR NOT EXISTS (SELECT 1 FROM #q11 WHERE ingredient_id = @missing AND available_qty = 0 AND shortage = 10)
       OR NOT EXISTS (SELECT 1 FROM dbo.v_inventory_available WHERE ingredient_id = @locked AND is_low_stock = 0)
        THROW 54981, N'Q11: available stock or dashboard distinction differs.', 1;
    SET @pass += 1;
    PRINT N'PASS Q11: stock 12 - 5 = 7, shortage 3, dashboard flag 0; equal excluded; missing stock shortage 10.';

    -- Q12 待提交/待审批使用建议记录上的状态和数量。
    SELECT ingredient_id, suggestion_status, current_qty, suggested_qty, purchase_order_id
    INTO #q12
    FROM dbo.v_replenishment_dashboard
    WHERE ingredient_id IN (@locked, @equal, @receipt) AND suggestion_status IN ('PENDING', 'SUBMITTED');

    IF (SELECT COUNT(*) FROM #q12) <> 2
       OR NOT EXISTS (SELECT 1 FROM #q12 WHERE ingredient_id = @locked AND suggestion_status = 'PENDING'
                      AND current_qty = 12 AND suggested_qty = 3 AND purchase_order_id IS NULL)
       OR NOT EXISTS (SELECT 1 FROM #q12 WHERE ingredient_id = @equal AND suggestion_status = 'SUBMITTED'
                      AND current_qty = 10 AND suggested_qty = 5 AND purchase_order_id IS NULL)
        THROW 54982, N'Q12: pending/submitted scope or recorded quantities differ.', 1;
    SET @pass += 1;
    PRINT N'PASS Q12: PENDING (12,3), SUBMITTED (10,5), APPROVED excluded.';

    -- Q13 一张采购单一行，同时检查部分收货和收齐的种子单。
    SELECT po.purchase_order_id, po.purchase_status, SUM(poi.ordered_qty) AS ordered_qty,
           SUM(poi.received_qty) AS received_qty, SUM(poi.ordered_qty - poi.received_qty) AS outstanding_qty
    INTO #q13
    FROM dbo.PurchaseOrder AS po
    JOIN dbo.PurchaseOrderItem AS poi ON poi.purchase_order_id = po.purchase_order_id
    WHERE po.purchase_order_id IN (@purchase, @closed)
    GROUP BY po.purchase_order_id, po.purchase_status;

    IF (SELECT COUNT(*) FROM #q13) <> 2
       OR NOT EXISTS (SELECT 1 FROM #q13 WHERE purchase_order_id = @purchase
                      AND purchase_status = 'PARTIALLY_RECEIVED' AND ordered_qty = 10 AND received_qty = 4 AND outstanding_qty = 6)
       OR NOT EXISTS (SELECT 1 FROM #q13 WHERE purchase_order_id = @closed
                      AND purchase_status = 'CLOSED' AND ordered_qty = received_qty AND outstanding_qty = 0)
        THROW 54983, N'Q13: order totals for partial or completed receipt differ.', 1;
    SET @pass += 1;
    PRINT N'PASS Q13: partial order (10,4,6); closed seed order has outstanding 0.';

    -- Q14 按原料和流水类型聚合，使用期初量重建收货原料的现有量。
    SELECT ingredient_id, movement_type, SUM(on_hand_delta) AS on_hand_delta,
           SUM(locked_delta) AS locked_delta, COUNT(*) AS movement_count
    INTO #q14
    FROM dbo.v_inventory_movement_history
    WHERE ingredient_id = @receipt
    GROUP BY ingredient_id, movement_type;

    IF (SELECT COUNT(*) FROM #q14) <> 1
       OR NOT EXISTS (SELECT 1 FROM #q14 WHERE movement_type = 'RECEIPT'
                      AND on_hand_delta = 4 AND locked_delta = 0 AND movement_count = 2)
       OR NOT EXISTS (SELECT 1 FROM dbo.Inventory WHERE ingredient_id = @receipt
                      AND on_hand_qty = 100 + (SELECT SUM(on_hand_delta) FROM #q14)
                      AND locked_qty = (SELECT SUM(locked_delta) FROM #q14))
        THROW 54984, N'Q14: movement aggregation or opening-stock reconciliation differs.', 1;
    SET @pass += 1;
    PRINT N'PASS Q14: two receipts roll up to (4,0); opening 100 + 4 = stock 104.';

    ROLLBACK TRANSACTION;
END TRY
BEGIN CATCH
    IF XACT_STATE() <> 0 ROLLBACK TRANSACTION;
    IF @impersonating = 1 REVERT;
    THROW;
END CATCH;

IF EXISTS (SELECT 1 FROM dbo.Ingredient WHERE ingredient_id IN (@locked, @equal, @missing, @receipt))
    THROW 54985, N'C NL2SQL: test ingredient remained after rollback.', 1;
DECLARE @result NVARCHAR(50) = CONCAT(N'RESULT: pass=', @pass, N' fail=0');
PRINT @result;
