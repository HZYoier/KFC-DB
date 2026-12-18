# 首轮人工修订对照（不覆盖模型原始回答）

> 原始 `Q??.txt` 原样保留；本文件只记录人工复核后应如何改，以及修订版在基线/回滚探针上的结果。完整归因见 [`docs/stage4/nl2sql-analysis.md`](../../../docs/stage4/nl2sql-analysis.md)。修订后的 SQL 与次轮对应题一致，均由 [`tools/check_nl2sql.py`](../../../tools/check_nl2sql.py) 实际执行，证据见 `execution-baseline.txt`、`execution-probes.txt` 及 `../nl2sql-round2/`。

| 题 | 首轮问题 | 人工修订 | 修订版核对结果 |
| --- | --- | --- | --- |
| Q04 | 连接 `ProductCategory` 全部分类，跨分类商品被重复计入；主分类标记和视图已给出的 `category_id` 没用上。 | 从 `Category LEFT JOIN v_settled_sales_line s ON s.category_id = c.category_id` 起聚合，或连接 `ProductCategory` 时加 `AND pc.is_primary = 1`；按分类名称排序。 | 基线主餐 28.90；跨分类探针主餐 19.00、小食饮品 9.90，合计 28.90 等于总净额。 |
| Q06 | `IN ('金卡','银卡')` 不是实存等级名，结果恒空。 | 精确写 `ml.level_name IN ('金卡会员','银卡会员')`，保留 `item_role='SELLABLE'`、折扣取 `discount_rate/discount_amount` 快照。 | 基线仍为空（两位金银卡顾客没有订单，是真实结果）；订单顾客改为金卡的探针返回 3 条收费明细。 |
| Q08 | 用“占位”`'SUCCESS'`，只筛当前未退款状态，漏 `REFUNDED` 的实付与退款。 | `WHERE payment_status IN ('SUCCESS','REFUNDED')`，按 `payment_method` 分组，`COUNT(*)`、`SUM(paid_amount)`、`SUM(refunded_amount)`；去掉占位注释。 | 基线 CASH 2 笔/28.90/0.00；第二条 CASH 全额退款探针返回 2 笔/28.90/19.00。 |
| Q15 | 把样例号码 `13800000000` 写死，无法查询题面所指的“某手机号”。 | 使用调用方参数 `@mobile`：`WHERE c.mobile = @mobile`，按 `ordered_at DESC, order_id DESC` 排序。 | 传 `13900000001` 返回该顾客 3 张订单，最近时间倒序；传不存在号码返回空集。 |
| Q11（口径收窄） | 公式正确，但额外限 `ingredient_status='ACTIVE'`，题面未要求，停用原料可能漏报。 | 去掉状态过滤，只保留 `available_qty < safety_stock_qty`，缺口 `safety_stock_qty - available_qty`，按缺口降序、原料编号升序。 | 锁库探针命中可售 37、安全线 40、缺口 3；无库存行原料命中可售 0、缺口 10。 |

## 修订版 SQL（已实际执行）

```sql
-- Q04：销售按主分类归属；无销售的分类保留为 0
SELECT c.category_name, COALESCE(SUM(s.net_amount), 0) AS net_sales_amount
FROM Category AS c
LEFT JOIN v_settled_sales_line AS s ON s.category_id = c.category_id
GROUP BY c.category_id, c.category_name
ORDER BY c.category_name;

-- Q06：使用完整会员等级名称；折扣为下单快照，仅收费售卖行
SELECT so.order_no, p.product_name, soi.discount_rate, soi.discount_amount
FROM SalesOrderItem AS soi
JOIN SalesOrder AS so ON so.order_id = soi.order_id
JOIN Customer AS c ON c.customer_id = so.customer_id
JOIN MemberLevel AS ml ON ml.member_level_id = c.member_level_id
JOIN Product AS p ON p.product_id = soi.product_id
WHERE soi.item_role = 'SELLABLE'
  AND ml.level_name IN ('金卡会员', '银卡会员')
ORDER BY so.order_no, p.product_name;

-- Q08：SUCCESS 与 REFUNDED 都是曾成功支付的资金流水
SELECT p.payment_method, COUNT(*) AS success_payment_count,
       SUM(p.paid_amount) AS total_paid_amount,
       SUM(p.refunded_amount) AS total_refunded_amount
FROM Payment AS p
WHERE p.payment_status IN ('SUCCESS', 'REFUNDED')
GROUP BY p.payment_method
ORDER BY p.payment_method;

-- Q11：只按可售量低于安全线筛选，不擅加原料启停过滤
SELECT v.ingredient_id, v.ingredient_name, v.unit_name, v.available_qty, v.safety_stock_qty,
       CAST(v.safety_stock_qty - v.available_qty AS DECIMAL(12,3)) AS shortage_qty
FROM v_inventory_available AS v
WHERE v.available_qty < v.safety_stock_qty
ORDER BY shortage_qty DESC, v.ingredient_id ASC;

-- Q15：@mobile 由调用方传入
SELECT so.order_no, so.order_status, so.total_amount, so.ordered_at
FROM Customer AS c
JOIN SalesOrder AS so ON so.customer_id = c.customer_id
WHERE c.mobile = @mobile
ORDER BY so.ordered_at DESC, so.order_id DESC;
```

修订版不是模型首轮原始输出；保留在此用于人工修改留痕，第二轮原始输出单独存于 `../nl2sql-round2/`。
