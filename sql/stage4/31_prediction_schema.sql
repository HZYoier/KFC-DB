-- 仅经 run_stage4.sql 部署。运行日期和训练元数据由整批商品共享。
IF @@TRANCOUNT = 0 THROW 54501, N'Use run_stage4.sql.', 1;
CREATE TABLE dbo.prediction_run (
    run_id bigint IDENTITY PRIMARY KEY,
    run_time datetime2(7) NOT NULL DEFAULT SYSDATETIME(),
    prediction_date date NOT NULL,
    train_start date NOT NULL,
    train_end date NOT NULL,
    dataset_version nvarchar(128) NOT NULL,
    model_name nvarchar(128) NOT NULL,
    model_version nvarchar(128) NOT NULL,
    status varchar(7) NOT NULL,
    failure_reason nvarchar(2048) NULL,
    CHECK ((status='SUCCESS' AND failure_reason IS NULL AND train_start<=train_end AND train_end<prediction_date)
        OR (status='FAILED' AND failure_reason IS NOT NULL))
);
CREATE INDEX IX_prediction_success ON dbo.prediction_run(prediction_date, run_id DESC)
    WHERE status='SUCCESS';

CREATE TABLE dbo.prediction_result (
    run_id bigint NOT NULL REFERENCES dbo.prediction_run,
    product_id bigint NOT NULL REFERENCES dbo.Product,
    raw_qty decimal(19,9) NOT NULL,
    predicted_qty AS CASE WHEN raw_qty<0 THEN 0 ELSE raw_qty END,
    rounded_qty AS CONVERT(bigint, CEILING(CASE WHEN raw_qty<0 THEN 0 ELSE raw_qty END)),
    PRIMARY KEY(run_id, product_id)
);

-- 保留当次配方，避免未来配方变更后无法解释建议。
CREATE TABLE dbo.prediction_usage (
    run_id bigint NOT NULL,
    product_id bigint NOT NULL,
    ingredient_id bigint NOT NULL REFERENCES dbo.Ingredient,
    qty_per_sale decimal(18,3) NOT NULL CHECK(qty_per_sale>0),
    PRIMARY KEY(run_id, product_id, ingredient_id),
    FOREIGN KEY(run_id, product_id) REFERENCES dbo.prediction_result
);
CREATE TABLE dbo.prediction_suggestion (
    run_id bigint NOT NULL REFERENCES dbo.prediction_run,
    ingredient_id bigint NOT NULL REFERENCES dbo.Ingredient,
    unit_name nvarchar(50) NOT NULL,
    demand_qty decimal(28,3) NOT NULL,
    safety_stock_qty decimal(12,3) NOT NULL,
    available_qty decimal(12,3) NOT NULL,
    suggested_qty AS CASE WHEN demand_qty+safety_stock_qty>available_qty
        THEN demand_qty+safety_stock_qty-available_qty ELSE 0 END,
    PRIMARY KEY(run_id, ingredient_id)
);
GO
