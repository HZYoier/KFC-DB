# 第四阶段自然语言问题清单

> 属主：A（汇总）。B/C 各补 3—5 个本域问题后替换或追加，总数保持 12—15。
> 每个问题只描述业务需求和核对方法，不提供 SQL 答案；SQL 由第 14 周两轮生成流程产出。

## 问题

### Q01 列出所有启用商品及其标准价
- 难度：简单
- 涉及：`Product`
- 预期：只返回 `status = 'ACTIVE'` 的商品，按商品编号排序。
- 核对：与商品维护页/`Product` 表直接查询结果一致。

### Q02 指定日期区间内的订单数、销售数量和净销售额
- 难度：中等
- 涉及：`v_settled_sales_line` 或 `SalesOrder` + `SalesOrderItem`
- 预期：只算已结算销售，日期以完成时间为准，销量为售卖行数量，金额为净额。
- 核对：与 `sp_sales_report` 同一区间汇总对比；空区间返回 0/0/0 的等价结果。

### Q03 按销售数量列出前 5 名商品
- 难度：中等
- 涉及：`v_settled_sales_line`、`Product`
- 预期：按商品汇总 `quantity`，降序取前 5，显示商品名和销量。
- 核对：与窗口排名/直接聚合结果对比；并列时说明排序规则。

### Q04 按商品分类统计净销售额
- 难度：中等
- 涉及：`Category`、`ProductCategory`、`v_settled_sales_line`
- 预期：每个分类一行，金额按已结算售卖行汇总，分类按名称排序。
- 核对：分类合计应等于同期总净额。

### Q05 统计各会员等级的顾客人数和平均积分
- 难度：简单
- 涉及：`MemberLevel`、`Customer`
- 预期：按等级分组，统计启用顾客人数和平均 `current_points`；无顾客的等级可为 0。
- 核对：总人数与 `Customer` 启用行数一致。

### Q06 查看金卡和银卡会员订单的折扣率与折扣额
- 难度：中等
- 涉及：`SalesOrder`、`SalesOrderItem`、`Customer`、`MemberLevel`
- 预期：只取 `SELLABLE` 行，展示订单号、商品、折扣率和折扣额；折扣是下单快照。
- 核对：抽样订单的 `discount_amount` 与支付详情/订单明细一致。

### Q07 统计自取和外送订单的数量、金额
- 难度：中等
- 涉及：`SalesOrder`
- 预期：按 `fulfillment_method` 分组，统计订单数和 `total_amount` 合计；状态范围要明确。
- 核对：两种履约方式合计等于对应筛选范围的订单总数。

### Q08 统计支付方式和退款金额
- 难度：中等
- 涉及：`Payment`
- 预期：按支付方式分组，统计成功支付笔数、实付合计、退款合计。
- 核对：退款合计不超过实付合计；与支付流水抽样对比。

### Q09 列出套餐及其子项和份数
- 难度：中等
- 涉及：`Product`、`ComboComponent`
- 预期：只取 `product_type = 'COMBO'` 的父商品，显示子商品名和份数。
- 核对：与套餐维护页一致；没有子项的套餐也应能识别。

### Q10 查询某商品配方需要的原料和用量
- 难度：简单
- 涉及：`ProductBom`、`Ingredient`、`Product`
- 预期：按商品编号返回原料名、单位和单份用量；商品不存在返回空。
- 核对：与 `v_product_bom_detail` 或商品配方页一致。

### Q11 列出可售量低于安全线的原料及缺口
- 难度：中等
- 涉及：`v_inventory_available`（`available_qty` = `on_hand_qty - locked_qty`）、`Ingredient`
- 预期：按 `available_qty < safety_stock_qty` 筛选，缺口为 `safety_stock_qty - available_qty`；缺库存行的原料按视图补零口径处理。
- 核对：用视图的可售量和安全线两列核对；不要直接用视图的 `is_low_stock`——库里该标记按现有量判断，锁库导致可售量跌破安全线时可能仍为 0（C 的 Q11 对照已确认）。

### Q12 列出待提交和待审批的补货建议
- 难度：中等
- 涉及：`ReplenishmentSuggestion`、`Ingredient`
- 预期：`suggestion_status IN ('PENDING','SUBMITTED')`；显示原料、建议记录中的 `current_qty` 和 `suggested_qty`；已审批、已驳回、已关闭排除。
- 核对：按建议 ID 与看板状态一致；不要拿实时库存替换建议记录里的 `current_qty`。

### Q13 统计采购单的订购量和未收量
- 难度：中等
- 涉及：`PurchaseOrder`、`PurchaseOrderItem`
- 预期：按采购单 ID 汇总 `ordered_qty`、`received_qty`、`ordered_qty - received_qty`；保留已收齐的单据（未收 0）和部分收货单据。
- 核对：与采购明细/收货页一致；不要在关联收货流水后再累计订购量，否则会重复放大。

### Q14 按原料和流水类型汇总库存变化
- 难度：较难
- 涉及：`InventoryMovement`、`Ingredient`、`Inventory`
- 预期：按 `ingredient_id, movement_type` 分组，分别累加有符号的 `on_hand_delta` 和 `locked_delta`，按原料排序。
- 核对：与 `v_inventory_movement_history` 对照时保留原料粒度；重建库存时把各类型变动合计后加期初量（期初只写 `Inventory`，不一定有对应流水），锁定量按从零开始的完整流水累计。不要用订单追溯视图直接汇总，连接明细会放大流水。

### Q15 查询某手机号顾客的最近订单
- 难度：中等
- 涉及：`Customer`、`SalesOrder`
- 预期：按手机号精确匹配，返回订单号、状态、金额、下单时间，按时间倒序。
- 核对：与顾客自助查单/订单页一致；手机号不存在返回空集。

## 后续补充规则

- B 的问题优先覆盖订单、支付、履约、套餐；C 的问题优先覆盖库存、补货、采购、审计。
- 新增问题必须有唯一编号，不覆盖已有问题；总数超过 15 时先删最简单或与已有问题重复的。
- 每个问题都要有“核对方法”，不能只写自然语言期望。
