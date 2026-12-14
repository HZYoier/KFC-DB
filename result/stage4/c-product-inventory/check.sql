-- 第 15 周 C 域字段对照。使用正式 v1.1 原始种子，在 B 的数据集导出前执行。
:on error exit
SET NOCOUNT ON;
IF NOT EXISTS (SELECT 1 FROM dbo.SchemaVersion WHERE version_code = N'v1.1')
    THROW 54980, N'Expected the v1.1 baseline.', 1;

DECLARE @pass INT = 0;
DECLARE @sold BIGINT, @expanded BIGINT;
SELECT @sold = SUM(CONVERT(BIGINT, quantity)) FROM dbo.v_settled_sales_line;
SELECT @expanded = SUM(CONVERT(BIGINT, s.quantity))
FROM dbo.v_settled_sales_line AS s
JOIN dbo.v_product_bom_detail AS b ON b.sale_product_id = s.product_id;
SELECT @sold AS sold_units, @expanded AS units_after_bom_join;
IF @sold IS NULL OR @sold <= 0 OR @expanded IS NULL OR @expanded <= @sold
    THROW 54981, N'Expected sales fan-out on the original multi-ingredient seed.', 1;
SET @pass += 1;

-- 单品、套餐各取一件。以 09a 中的配方为独立期望值，覆盖共用原料与两份饮料。
DECLARE @expected TABLE (
    product_id BIGINT, ingredient_id BIGINT, unit_name NVARCHAR(50), qty DECIMAL(12,3),
    PRIMARY KEY (product_id, ingredient_id)
);
INSERT @expected VALUES
    (1, 1, N'片', 1), (1, 2, N'片', 1), (1, 3, N'克', 30), (1, 4, N'克', 20),
    (5, 1, N'片', 2), (5, 2, N'片', 2), (5, 3, N'克', 50), (5, 4, N'克', 45),
    (5, 6, N'毫升', 600);

SELECT sale_product_id AS product_id, ingredient_id, unit_name, SUM(qty_per_sale) AS qty
INTO #usage
FROM dbo.v_product_bom_detail
WHERE sale_product_id IN (1, 5)
GROUP BY sale_product_id, ingredient_id, unit_name;
IF EXISTS (SELECT product_id, ingredient_id, unit_name, qty FROM @expected
           EXCEPT SELECT product_id, ingredient_id, unit_name, qty FROM #usage)
   OR EXISTS (SELECT product_id, ingredient_id, unit_name, qty FROM #usage
              EXCEPT SELECT product_id, ingredient_id, unit_name, qty FROM @expected)
    THROW 54982, N'Single or combo usage differs from 09a.', 1;
SET @pass += 1;

-- 先合并商品需求，再按原料匹配一次库存。库存视图缺行补零，另查原表覆盖率。
SELECT ingredient_id, unit_name, SUM(qty) AS required_qty
INTO #demand
FROM #usage
GROUP BY ingredient_id, unit_name;
IF (SELECT COUNT(*) FROM #demand) <> 5
   OR EXISTS (SELECT 1 FROM #demand AS d
              LEFT JOIN dbo.Inventory AS i ON i.ingredient_id = d.ingredient_id
              LEFT JOIN dbo.v_inventory_available AS v ON v.ingredient_id = d.ingredient_id
              WHERE i.ingredient_id IS NULL OR v.ingredient_id IS NULL OR v.unit_name <> d.unit_name
                 OR v.available_qty <> i.on_hand_qty - i.locked_qty)
    THROW 54983, N'Ingredient coverage, unit or availability mismatch.', 1;
SET @pass += 1;
SELECT ingredient_id, unit_name, required_qty FROM #demand ORDER BY ingredient_id;
DECLARE @result NVARCHAR(60) = CONCAT(N'RESULT: pass=', @pass, N' fail=0');
PRINT @result;
