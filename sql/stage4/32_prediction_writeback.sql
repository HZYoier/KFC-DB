-- 仅经 run_stage4.sql 部署。按预测日和商品取最新成功值。共享原料建议必须按同一 run_id 读取。
CREATE VIEW dbo.v_latest_prediction
AS
SELECT r.prediction_date, p.run_id, p.product_id, p.raw_qty, p.predicted_qty, p.rounded_qty
FROM dbo.prediction_run r
JOIN dbo.prediction_result p ON p.run_id=r.run_id
WHERE r.status='SUCCESS' AND NOT EXISTS (
    SELECT 1 FROM dbo.prediction_run n JOIN dbo.prediction_result x ON x.run_id=n.run_id
    WHERE n.prediction_date=r.prediction_date AND x.product_id=p.product_id
    AND n.status='SUCCESS' AND n.run_id>r.run_id
);
GO
CREATE PROCEDURE dbo.sp_write_prediction
    @prediction_date date, @train_start date, @train_end date,
    @dataset_version nvarchar(128), @model_name nvarchar(128), @model_version nvarchar(128),
    @expected_count int, @results nvarchar(max)=NULL, @failure_reason nvarchar(2048)=NULL,
    @run_id bigint=NULL OUTPUT
AS
BEGIN
    SET NOCOUNT ON;
    IF @@TRANCOUNT<>0 THROW 54502, N'Use an autocommit connection.', 1;
    SET XACT_ABORT ON;
    IF @prediction_date IS NULL OR @train_start IS NULL OR @train_end IS NULL
        OR NULLIF(TRIM(@dataset_version),'') IS NULL OR NULLIF(TRIM(@model_name),'') IS NULL
        OR NULLIF(TRIM(@model_version),'') IS NULL
        THROW 54503, N'Missing run metadata.', 1;

    -- 先持久化失败占位。中断或回滚不会暴露半批成功数据。
    INSERT dbo.prediction_run(prediction_date,train_start,train_end,dataset_version,
        model_name,model_version,status,failure_reason)
    VALUES(@prediction_date,@train_start,@train_end,@dataset_version,@model_name,@model_version,
        'FAILED',COALESCE(NULLIF(TRIM(@failure_reason),''),N'Write interrupted'));
    SET @run_id=SCOPE_IDENTITY();
    IF @failure_reason IS NULL
    BEGIN TRY
        BEGIN TRANSACTION;
        IF @train_start>@train_end OR @train_end>=@prediction_date
            THROW 54504, N'Invalid training window.', 1;
        IF ISNULL(ISJSON(@results, ARRAY),0)<>1 OR ISNULL(@expected_count,0)<1
            THROW 54505, N'Expected a nonempty prediction array.', 1;

        SELECT product_id,raw_qty INTO #items FROM OPENJSON(@results)
            WITH (product_id bigint, raw_qty decimal(19,9));
        IF (SELECT COUNT(*) FROM #items)<>@expected_count
            OR (SELECT COUNT(DISTINCT product_id) FROM #items)<>@expected_count
            OR EXISTS (SELECT 1 FROM #items WHERE raw_qty IS NULL)
            THROW 54506, N'Incomplete or duplicate product results.', 1;

        INSERT dbo.prediction_result(run_id,product_id,raw_qty)
        SELECT @run_id,product_id,raw_qty FROM #items;

        INSERT dbo.prediction_usage(run_id,product_id,ingredient_id,qty_per_sale)
        SELECT @run_id,i.product_id,b.ingredient_id,SUM(b.qty_per_sale)
        FROM #items i JOIN dbo.v_product_bom_detail b ON b.sale_product_id=i.product_id
        GROUP BY i.product_id,b.ingredient_id;
        IF (SELECT COUNT(DISTINCT product_id) FROM dbo.prediction_usage WHERE run_id=@run_id)<>@expected_count
            THROW 54507, N'Missing product recipe.', 1;

        INSERT dbo.prediction_suggestion(run_id,ingredient_id,unit_name,demand_qty,safety_stock_qty,available_qty)
        SELECT @run_id,u.ingredient_id,v.unit_name,SUM(p.rounded_qty*u.qty_per_sale),
               v.safety_stock_qty,v.available_qty
        FROM dbo.prediction_usage u
        JOIN dbo.prediction_result p ON p.run_id=u.run_id AND p.product_id=u.product_id
        JOIN dbo.v_inventory_available v ON v.ingredient_id=u.ingredient_id
        WHERE u.run_id=@run_id AND v.updated_at IS NOT NULL
        GROUP BY u.ingredient_id,v.unit_name,v.safety_stock_qty,v.available_qty;
        IF @@ROWCOUNT<>(SELECT COUNT(DISTINCT ingredient_id) FROM dbo.prediction_usage WHERE run_id=@run_id)
            THROW 54508, N'Missing inventory snapshot.', 1;

        UPDATE dbo.prediction_run SET status='SUCCESS',failure_reason=NULL WHERE run_id=@run_id;
        COMMIT;
    END TRY
    BEGIN CATCH
        IF XACT_STATE()<>0 ROLLBACK;
        UPDATE dbo.prediction_run SET failure_reason=ERROR_MESSAGE() WHERE run_id=@run_id;
        THROW;
    END CATCH;
    SELECT run_id,status,failure_reason FROM dbo.prediction_run WHERE run_id=@run_id;
END;
GO
-- 独立批处理角色，不改变员工权限码和岗位映射。
CREATE ROLE prediction_writer AUTHORIZATION dbo;
GRANT EXECUTE ON dbo.sp_write_prediction TO prediction_writer;
GRANT SELECT ON dbo.v_latest_prediction TO prediction_writer;
GRANT SELECT ON dbo.prediction_run TO prediction_writer;
GRANT SELECT ON dbo.prediction_result TO prediction_writer;
GRANT SELECT ON dbo.prediction_usage TO prediction_writer;
GRANT SELECT ON dbo.prediction_suggestion TO prediction_writer;
GO
