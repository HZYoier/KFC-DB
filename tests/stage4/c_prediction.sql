-- 仅用于全新一次性 v1.2 种子库。写回过程独立提交，测试结束销毁验证库。
SET NOCOUNT ON;
IF DB_NAME()<>'KFC_DB' OR EXISTS(SELECT 1 FROM dbo.prediction_run)
    THROW 54590,N'Expected fresh test database.',1;
CREATE USER c_prediction_test WITHOUT LOGIN;
ALTER ROLE prediction_writer ADD MEMBER c_prediction_test;
DECLARE @first bigint,@second bigint,@failed bigint,@pass int=0;
EXECUTE AS USER='c_prediction_test';
BEGIN TRY
    IF HAS_PERMS_BY_NAME('dbo.prediction_result','OBJECT','INSERT')<>0
        OR HAS_PERMS_BY_NAME('dbo.prediction_run','OBJECT','UPDATE')<>0
        OR HAS_PERMS_BY_NAME('dbo.prediction_suggestion','OBJECT','DELETE')<>0
        THROW 54591,N'Unexpected direct writes.',1;
    SET @pass+=1;
    EXEC dbo.sp_write_prediction '20261216','20260917','20261215','fixture','LinearRegression','1',2,
        N'[{"product_id":1,"raw_qty":1.2},{"product_id":5,"raw_qty":0.5}]',NULL,@first OUTPUT;
    IF NOT EXISTS(SELECT 1 FROM dbo.prediction_result WHERE run_id=@first AND product_id=1 AND raw_qty=1.2 AND rounded_qty=2)
        OR (SELECT COUNT(*) FROM dbo.prediction_suggestion WHERE run_id=@first)<>5
        OR NOT EXISTS(SELECT 1 FROM dbo.prediction_suggestion WHERE run_id=@first AND ingredient_id=1 AND demand_qty=4 AND suggested_qty=4)
        OR NOT EXISTS(SELECT 1 FROM dbo.prediction_suggestion WHERE run_id=@first AND ingredient_id=2 AND demand_qty=4 AND suggested_qty=0)
        THROW 54592,N'Wrong shared demand or stock.',1;
    SET @pass+=1;
    EXEC dbo.sp_write_prediction '20261216','20260917','20261215','fixture','LinearRegression','2',2,
        N'[{"product_id":1,"raw_qty":-1.5},{"product_id":5,"raw_qty":0}]',NULL,@second OUTPUT;
    IF @second<=@first OR NOT EXISTS(SELECT 1 FROM dbo.prediction_result WHERE run_id=@second AND raw_qty=-1.5 AND predicted_qty=0 AND rounded_qty=0)
        THROW 54593,N'Wrong clipping or rerun.',1;
    SET @pass+=1;
    EXEC dbo.sp_write_prediction '20261216','20260917','20261215','fixture','LinearRegression','3',0,
        NULL,N'insufficient samples',@failed OUTPUT;
    IF NOT EXISTS(SELECT 1 FROM dbo.prediction_run WHERE run_id=@failed AND status='FAILED' AND failure_reason=N'insufficient samples')
        THROW 54594,N'Missing training failure.',1;
    SET @pass+=1;
    REVERT;
END TRY
BEGIN CATCH
    IF XACT_STATE()<>0 ROLLBACK;
    REVERT;
    THROW;
END CATCH;
ALTER ROLE prediction_writer DROP MEMBER c_prediction_test;
DROP USER c_prediction_test;
BEGIN TRY
    EXEC dbo.sp_write_prediction '20261216','20260917','20261215','fixture','LR','4',2,
        N'[{"product_id":1,"raw_qty":1},{"product_id":1,"raw_qty":2}]';
    THROW 54595,N'Duplicate accepted.',1;
END TRY
BEGIN CATCH
    IF ERROR_NUMBER()<>54506 OR ERROR_MESSAGE()<>N'Incomplete or duplicate product results.' THROW;
    SET @pass+=1;
END CATCH;
BEGIN TRY
    EXEC dbo.sp_write_prediction '20261216','20260917','20261216','fixture','LR','5',1,
        N'[{"product_id":1,"raw_qty":1}]';
    THROW 54596,N'Future training accepted.',1;
END TRY
BEGIN CATCH
    IF ERROR_NUMBER()<>54504 OR ERROR_MESSAGE()<>N'Invalid training window.' THROW;
    SET @pass+=1;
END CATCH;
-- 在最后一个写表步骤注入异常，验证商品、配方和建议全部回滚。
EXEC(N'CREATE TRIGGER dbo.c_test_failure ON dbo.prediction_suggestion AFTER INSERT AS
    THROW 54599,N''Injected suggestion failure.'',1;');
BEGIN TRY
    EXEC dbo.sp_write_prediction '20261216','20260917','20261215','fixture','LR','6',1,
        N'[{"product_id":1,"raw_qty":1}]';
    THROW 54597,N'Failure ignored.',1;
END TRY
BEGIN CATCH
    IF ERROR_NUMBER()<>54599 OR ERROR_MESSAGE()<>N'Injected suggestion failure.' THROW;
END CATCH;
DROP TRIGGER dbo.c_test_failure;
IF (SELECT COUNT(*) FROM dbo.prediction_run WHERE status='FAILED')<>4
    OR NOT EXISTS(SELECT 1 FROM dbo.prediction_run WHERE status='FAILED' AND failure_reason=N'Injected suggestion failure.')
    OR (SELECT COUNT(*) FROM dbo.prediction_result)<>4
    OR (SELECT COUNT(*) FROM dbo.prediction_usage)<>18
    OR (SELECT COUNT(*) FROM dbo.prediction_suggestion)<>10
    THROW 54598,N'Incomplete rollback or lost history.',1;
SET @pass+=1;
IF (SELECT COUNT(*) FROM dbo.v_latest_prediction WHERE run_id=@second)<>2
    OR (SELECT COUNT(*) FROM dbo.v_latest_prediction)<>2
    THROW 54589,N'Latest successful run mismatch.',1;
SET @pass+=1;
DECLARE @partial bigint;
EXEC dbo.sp_write_prediction '20261216','20260917','20261215','fixture','LR','7',1,
    N'[{"product_id":1,"raw_qty":2}]',NULL,@partial OUTPUT;
IF NOT EXISTS(SELECT 1 FROM dbo.v_latest_prediction WHERE product_id=1 AND run_id=@partial)
    OR NOT EXISTS(SELECT 1 FROM dbo.v_latest_prediction WHERE product_id=5 AND run_id=@second)
    OR (SELECT COUNT(*) FROM dbo.v_latest_prediction)<>2
    THROW 54588,N'Latest per product mismatch.',1;
SET @pass+=1;
SELECT run_id,status,failure_reason FROM dbo.prediction_run ORDER BY run_id;
DECLARE @message nvarchar(60)=CONCAT('RESULT: pass=',@pass,' fail=0');
PRINT @message;
GO
