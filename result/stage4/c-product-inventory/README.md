# 第 15 周商品与库存字段交接

成员 C，2026-12-14。基于 `423e463` 的正式 v1.1 库和原始种子，供 B 提取日销量、A 对接预测输出时核对。本节保留早期字段核对。2026-12-23 已完成 B 的模拟历史对账，见[联调验收](../c-receipt/live-replay.md)。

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

## 第 15 周导出文件对账

本周要求近 90 天的合成订单、明细、商品和库存数据体现工作日、周末、节假日的销量差异，建议将合成历史保存在数据库。请在数据说明中列出起止日期、节假日安排、商品范围、订单筛选、销量单位、字段含义和训练测试边界，方便复核。原始种子只有一天产生成交，无法展示三类日期的销量差异。

用 [check_dataset.py](check_dataset.py) 在本机 `.\SQLEXPRESS` 的 `KFC_DB` 上只读对账。可用 `--database` 指定实际存放结算视图的历史库。数据库应与导出时一致，使用 Windows 认证和 pyodbc。下例路径、首日和节假日仅用于说明参数，换成实际值，每个节假日分别传一次 `--holiday`。

```powershell
python result/stage4/c-product-inventory/check_dataset.py full.csv train.csv test.csv --start 2026-09-01 --holiday 2026-10-01 --holiday 2026-10-02
```

三个 UTF-8 CSV 默认使用 `product_id sale_date sold_qty`，列名可按此顺序用 `--columns` 指定。日期用 YYYY-MM-DD，销量为非负整数。工具按截至窗口末日有已结算销售的启用商品核对，包含窗口前有销售、窗口内销量全零的商品。三项通过条件如下。

1. 每个应有商品在 90 天内每天恰有一行。
2. 训练集最晚日期早于测试集最早日期，合并后的商品、日期和销量与完整集一致。
3. 逐商品、逐日与销售视图对账，缺销量按零核对。

另列三类日期的天数和日均总销量。指定节假日优先，剩余周六日计周末，其余计工作日。按合成规则人工复核差异，调休安排需与 B 的日历另行比对。通过计数仅覆盖上述三项，其他特征列和三类日期的分布仍需单独核对。

**工具自测**（2026-12-14）。用正式 v1.1 种子从订单头和明细独立统计，以最后成交日为末日，在仓库外补齐 90 天，前 70 天训练，后 20 天测试。第 8 天仅作为节假日参数测试。重复行、缺日、拆分跨期、子集销量不一致、与库中销量不符、多出商品六种错误均被识别。本次自测早于 B 的交付。

```text
products=1 rows=90 train=70 test=20 sold=2 zero_rows=89
RESULT: pass=3 fail=0
Negative cases: 6/6
```

`check_dataset.py` 的 SHA-256（UTF-8、CRLF）为 `c14d3f903f7db19da628c6e1e6575a73447f11e5042a845e3484814af34f5c4b`。
