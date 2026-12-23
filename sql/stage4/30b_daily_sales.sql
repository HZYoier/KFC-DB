-- Apply after v1.1, before run_stage4 so the table is part of the schema digest.
IF OBJECT_ID('dbo.Stage4DailySales','U') IS NULL
    CREATE TABLE dbo.Stage4DailySales(
        sale_date date NOT NULL, product_id bigint NOT NULL REFERENCES dbo.Product(product_id),
        product_name nvarchar(100) NOT NULL, product_type varchar(10) NOT NULL,
        weekday_no tinyint NOT NULL CHECK(weekday_no BETWEEN 1 AND 7),
        is_weekend bit NOT NULL, is_holiday bit NOT NULL,
        split varchar(5) NOT NULL CHECK(split IN ('train','test')),
        opening_sellable_units int NULL, sold_qty bigint NOT NULL CHECK(sold_qty>=0),
        dataset_version nvarchar(128) NOT NULL,
        PRIMARY KEY(sale_date,product_id), CHECK(sold_qty<=opening_sellable_units)
    );
