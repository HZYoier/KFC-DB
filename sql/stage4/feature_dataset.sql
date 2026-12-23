-- Run in the forecast database after v1.2. By default read local settled sales.
-- The B runner binds the source database and cutoff in a transaction.
SET NOCOUNT ON;
SET XACT_ABORT ON;
DECLARE @end date = COALESCE(CONVERT(date, SESSION_CONTEXT(N'b_end')), DATEADD(day,-1,CONVERT(date,GETDATE())));
DECLARE @start date = DATEADD(day,-89,@end), @stop date = DATEADD(day,1,@end);
DECLARE @source nvarchar(64) = COALESCE(CONVERT(nvarchar(64),SESSION_CONTEXT(N'b_source')),N'local');
IF OBJECT_ID('tempdb..#opening') IS NULL
    CREATE TABLE #opening(sale_date date, product_id bigint, capacity int, PRIMARY KEY(sale_date,product_id));

;WITH calendar AS (
    SELECT @start AS d UNION ALL SELECT DATEADD(day,1,d) FROM calendar WHERE d<@end
), sales AS (
    SELECT i.product_id, CAST(o.completed_at AS date) AS d, SUM(CONVERT(bigint,i.quantity)) AS qty
    FROM /*source*/dbo.SalesOrder o JOIN /*source*/dbo.SalesOrderItem i ON i.order_id=o.order_id
    WHERE o.order_status IN ('PICKED_UP','COMPLETED') AND o.completed_at < @stop
      AND i.item_role='SELLABLE' AND i.quantity>0
    GROUP BY i.product_id, CAST(o.completed_at AS date)
), eligible AS (
    SELECT p.product_id,p.product_name,p.product_type FROM /*source*/dbo.Product p
    WHERE p.status='ACTIVE' AND EXISTS(SELECT 1 FROM sales s WHERE s.product_id=p.product_id)
)
SELECT c.d AS sale_date,p.product_id,p.product_name,p.product_type,
    1+((DATEDIFF(day,'19000101',c.d)%7+7)%7) AS weekday_no,
    CONVERT(bit,IIF(((DATEDIFF(day,'19000101',c.d)%7+7)%7)>=5,1,0)) AS is_weekend,
    CONVERT(bit,IIF(MONTH(c.d)=10 AND DAY(c.d)=1,1,0)) AS is_holiday,
    IIF(c.d<DATEADD(day,72,@start),'train','test') AS split,
    a.capacity AS opening_sellable_units, ISNULL(s.qty,0) AS sold_qty
INTO #grid
FROM calendar c CROSS JOIN eligible p
LEFT JOIN sales s ON s.product_id=p.product_id AND s.d=c.d
LEFT JOIN #opening a ON a.product_id=p.product_id AND a.sale_date=c.d;
IF NOT EXISTS(SELECT 1 FROM #grid) THROW 54701,N'No eligible sales history',1;
DECLARE @version nvarchar(128)=CONCAT('b4-',@source,'-',CONVERT(char(8),@end,112),'-',
    LEFT(CONVERT(varchar(64),HASHBYTES('SHA2_256',(SELECT * FROM #grid ORDER BY sale_date,product_id FOR JSON PATH)),2),24));

BEGIN TRANSACTION;
DELETE FROM dbo.Stage4DailySales WITH (TABLOCKX);
INSERT dbo.Stage4DailySales(sale_date,product_id,product_name,product_type,weekday_no,is_weekend,
    is_holiday,split,opening_sellable_units,sold_qty,dataset_version)
SELECT sale_date,product_id,product_name,product_type,weekday_no,is_weekend,is_holiday,split,
    opening_sellable_units,sold_qty,@version FROM #grid;
IF DATABASE_PRINCIPAL_ID('prediction_writer') IS NOT NULL
    GRANT SELECT ON dbo.Stage4DailySales TO prediction_writer;
COMMIT;
DROP TABLE #grid;
DROP TABLE #opening;
SELECT * FROM dbo.Stage4DailySales ORDER BY sale_date,product_id;
