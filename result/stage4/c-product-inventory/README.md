# 第 15 周商品与库存字段交接

成员 C，2026-12-14。基于 `423e463` 的正式 v1.1 库和原始种子，供 B 提取日销量、A 对接预测输出时核对。B 的提取脚本和 CSV 尚待交付，本轮覆盖源字段和用料换算。

## 首轮差异与归因

直接汇总 `v_settled_sales_line.quantity` 得到 2 件。按商品连接 `v_product_bom_detail` 再合计同一列得到 8 件。种子里的香辣鸡腿堡每件用 4 种原料，连接后每条销售明细出现 4 次。这个对照专门复现重复计数的风险。

## 交接与核对方法

1. **日销量**按 `product_id` 和 `completed_at` 的日期汇总已结算销售视图中的 `quantity`，单位为件。套餐只计销售父行。商品范围按 [计划 §4](../../../docs/stage4/three-person-implementation-plan.md) 筛选。B 交付后按同一日期区间逐商品、逐日对账，并检查连续 90 天、无销量日补零、训练集末日早于测试集首日。
2. **原料需求**用销售商品键关联配方视图的 `sale_product_id`。按商品和 `ingredient_id` 汇总 `qty_per_sale`，乘相应商品件数后按原料合计。套餐的子项份数已计入视图。双人分享餐中两份可乐合计用原浆 600 毫升，重复乘子项份数会算成 1200 毫升。
3. **库存**按 `ingredient_id` 关联 `v_inventory_available`，沿用 `unit_name`。同种原料在不同商品间共用，只对合计需求匹配一次库存。现有量、锁定量和可售量均为当前快照，历史日期的库存需要对应时点的数据。下表是用料需求，实际建议补货量还取决于库存和补货策略。

字段依据见 [销售视图](../../../sql/stage3/21b_order_programmability.sql)、[配方视图](../../../sql/stage1/07a_master_views_queries.sql)、[库存视图](../../../sql/stage1/07c_inventory_views_queries.sql)和 [09a 种子](../../../sql/stage1/09a_master_seed_data.sql)。

## 终轮复跑

按[正式入口](../../stage3/README.md)从空实例部署到 v1.1。用 [check.sql](check.sql) 先复现销售行重复，再独立核对 1 件香辣鸡腿堡和 1 件双人分享餐的用料及库存映射。该组合是换算样例，与前面的真实销量分开取数。

```powershell
sqlcmd -S '.\SQLEXPRESS' -E -C -f 65001 -b -I -W -s '|' -d KFC_DB -i 'result/stage4/c-product-inventory/check.sql'
```

部署和对照脚本退出码均为 0，执行后已清理本次验证库。

```text
sold_units|units_after_bom_join
----------|--------------------
2|8
ingredient_id|unit_name|required_qty
-------------|---------|------------
1|片|3.000
2|片|3.000
3|克|80.000
4|克|65.000
6|毫升|600.000
RESULT: pass=3 fail=0
```

`check.sql` 的 SHA-256（UTF-8、CRLF）为 `66bc0be21bfa418b75742611ecff795cef01a5138449bf3308371bc7263ec601`。
