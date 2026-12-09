# 第四阶段数据库模式上下文（NL2SQL）

> 生成日期：2026-12-09；数据库：`KFC_DB`，`SchemaVersion` = v1.1；SQL Server 2025（本机 `localhost`）。
> 用途：第 14 周自然语言转 SQL 的模式上下文。只含业务表/视图、字段、主外键和业务口径；不含口令、连接串、API key。

## 1. 查询口径（生成 SQL 前先读）

- **已结算销售**：`SalesOrder.order_status IN ('PICKED_UP','COMPLETED')` 且 `completed_at IS NOT NULL`；优先读 `v_settled_sales_line`。
- **售卖/组件**：`SalesOrderItem.item_role` 为 `SELLABLE` 才是收费行；`COMPONENT` 是套餐展开的配餐子行，通常数量已按整单放大、单价为 0。
- **商品/金额**：`SalesOrderItem.unit_price` 是下单成交价快照；`discount_rate`/`discount_amount` 是 v1.1 折扣快照；不要用当前促销价回算历史订单。
- **库存**：`on_hand_qty` 现有量，`locked_qty` 锁定量，可售量 = `on_hand_qty - locked_qty`；数量类型为 `DECIMAL(12,3)`。
- **日期**：报表明细按完成日期 `completed_at`；日期区间使用 `>= start AND < DATEADD(DAY,1,end)`。
- **状态值**：订单、支付、配送、建议、采购等 `status` 列在 CHECK 约束中枚举；生成 SQL 时不要臆造新状态值，拿不准就只用文本“状态”而不硬编码。

## 2. 关键字段说明

| 字段 | 所在表/视图 | 含义 |
| --- | --- | --- |
| `status` | Product/Category/Ingredient/Customer/MemberLevel/Promotion 等 | 主数据启停状态；具体取值以各表 CHECK 约束为准，常见 `ACTIVE`/`INACTIVE` |
| `order_status` | SalesOrder | 订单生命周期状态；销售统计只认 `PICKED_UP`、`COMPLETED` 两种终态 |
| `fulfillment_method` | SalesOrder | `PICKUP` 自取、`DELIVERY` 外送 |
| `item_role` | SalesOrderItem | `SELLABLE` 收费售卖行；`COMPONENT` 套餐配餐子行，不计销售额 |
| `quantity` | SalesOrderItem | 售卖行是下单数量；组件行是已按整单展开的配餐数量 |
| `unit_price` | SalesOrderItem | 下单时成交价快照，不是当前商品标准价/促销价 |
| `discount_rate` / `discount_amount` | SalesOrderItem | v1.1 折扣率与行折扣额快照；历史订单不随会员等级变化 |
| `on_hand_qty` / `locked_qty` | Inventory | 现有量 / 锁定量；可售量 = 现有量 − 锁定量 |
| `safety_stock_qty` | Ingredient | 原料安全库存线，用于低库存和补货建议 |
| `movement_type` | InventoryMovement | `LOCK` 锁库、`RELEASE` 释放、`CONSUME` 实扣、`ADJUSTMENT` 调整、`RECEIPT` 收货等 |
| `reference_type` / `reference_id` | InventoryMovement | 流水关联的业务对象（如订单/采购单） |
| `ledger_status` | PointLedger | 积分流水状态；只有生效流水计入积分 |
| `is_primary` | ProductCategory | 商品的主分类标记 |

## 2. 业务表

### Category

商品分类。

| 字段 | 类型 | 空 | 键 | 说明 |
| --- | --- | --- | --- | --- |
| `category_id` | bigint | N | PK | |
| `category_name` | nvarchar(100) | N |  | |
| `status` | varchar(20) | N |  | |
### Product

商品主数据：标准价、类型（SINGLE/COMBO）、状态。

| 字段 | 类型 | 空 | 键 | 说明 |
| --- | --- | --- | --- | --- |
| `product_id` | bigint | N | PK | |
| `product_name` | nvarchar(100) | N |  | |
| `base_price` | decimal(10,2) | N |  | |
| `product_type` | varchar(20) | N |  | |
| `status` | varchar(20) | N |  | |
### ProductCategory

商品与分类的多对多关系，is_primary 标主分类。

| 字段 | 类型 | 空 | 键 | 说明 |
| --- | --- | --- | --- | --- |
| `product_id` | bigint | N | PK FK | |
| `category_id` | bigint | N | PK FK | |
| `is_primary` | bit | N |  | |

外键：`category_id -> Category.category_id`；`product_id -> Product.product_id`

### Ingredient

原料主数据：名称、单位、安全库存、状态。

| 字段 | 类型 | 空 | 键 | 说明 |
| --- | --- | --- | --- | --- |
| `ingredient_id` | bigint | N | PK | |
| `ingredient_name` | nvarchar(100) | N |  | |
| `unit_name` | nvarchar(100) | N |  | |
| `safety_stock_qty` | decimal(12,3) | N |  | |
| `status` | varchar(20) | N |  | |
### ProductBom

商品配方：商品与原料的用量关系。

| 字段 | 类型 | 空 | 键 | 说明 |
| --- | --- | --- | --- | --- |
| `product_id` | bigint | N | PK FK | |
| `ingredient_id` | bigint | N | PK FK | |
| `usage_qty` | decimal(12,3) | N |  | |

外键：`ingredient_id -> Ingredient.ingredient_id`；`product_id -> Product.product_id`

### ComboComponent

套餐父商品与子商品的组成及份数。

| 字段 | 类型 | 空 | 键 | 说明 |
| --- | --- | --- | --- | --- |
| `combo_product_id` | bigint | N | PK FK | |
| `child_product_id` | bigint | N | PK FK | |
| `quantity` | int | N |  | |

外键：`child_product_id -> Product.product_id`；`combo_product_id -> Product.product_id`

### MemberLevel

会员等级：名称、积分倍率、升级门槛、状态。

| 字段 | 类型 | 空 | 键 | 说明 |
| --- | --- | --- | --- | --- |
| `member_level_id` | bigint | N | PK | |
| `level_name` | nvarchar(100) | N |  | |
| `point_multiplier` | decimal(5,2) | N |  | |
| `threshold_points` | int | N |  | |
| `status` | varchar(20) | N |  | |
### Customer

顾客档案：手机号、类型、会员等级、当前积分、状态。

| 字段 | 类型 | 空 | 键 | 说明 |
| --- | --- | --- | --- | --- |
| `customer_id` | bigint | N | PK | |
| `mobile` | varchar(20) | N |  | |
| `customer_type` | varchar(20) | N |  | |
| `member_level_id` | bigint | Y | FK | |
| `current_points` | int | N |  | |
| `status` | varchar(20) | N |  | |

外键：`member_level_id -> MemberLevel.member_level_id`

### Promotion

促销活动头：类型、起止时间、状态。

| 字段 | 类型 | 空 | 键 | 说明 |
| --- | --- | --- | --- | --- |
| `promotion_id` | bigint | N | PK | |
| `promotion_name` | nvarchar(100) | N |  | |
| `promotion_type` | varchar(20) | N |  | |
| `start_at` | datetime2 | N |  | |
| `end_at` | datetime2 | N |  | |
| `status` | varchar(20) | N |  | |
### PromotionProductRule

促销规则：商品、星期、时间段、促销价、优先级。

| 字段 | 类型 | 空 | 键 | 说明 |
| --- | --- | --- | --- | --- |
| `promotion_rule_id` | bigint | N | PK | |
| `promotion_id` | bigint | N | FK | |
| `product_id` | bigint | N | FK | |
| `weekday_no` | int | N |  | |
| `start_time` | time | N |  | |
| `end_time` | time | N |  | |
| `promo_price` | decimal(10,2) | N |  | |
| `priority` | int | N |  | |

外键：`product_id -> Product.product_id`；`promotion_id -> Promotion.promotion_id`

### SalesOrder

订单头：订单号、顾客、状态、履约方式、金额、各阶段时间。

| 字段 | 类型 | 空 | 键 | 说明 |
| --- | --- | --- | --- | --- |
| `order_id` | bigint | N | PK | |
| `order_no` | varchar(50) | N |  | |
| `customer_id` | bigint | N | FK | |
| `order_status` | varchar(20) | N |  | |
| `fulfillment_method` | varchar(20) | N |  | |
| `pickup_code` | varchar(20) | Y |  | |
| `total_amount` | decimal(10,2) | N |  | |
| `ordered_at` | datetime2 | N |  | |
| `paid_at` | datetime2 | Y |  | |
| `production_started_at` | datetime2 | Y |  | |
| `production_finished_at` | datetime2 | Y |  | |
| `completed_at` | datetime2 | Y |  | |
| `cancelled_at` | datetime2 | Y |  | |
| `created_at` | datetime2 | N |  | |
| `updated_at` | datetime2 | N |  | |

外键：`customer_id -> Customer.customer_id`

### SalesOrderItem

订单明细：售卖行/套餐组件行、数量、成交价、折扣快照。

| 字段 | 类型 | 空 | 键 | 说明 |
| --- | --- | --- | --- | --- |
| `order_item_id` | bigint | N | PK | |
| `order_id` | bigint | N | FK | |
| `product_id` | bigint | N | FK | |
| `parent_order_item_id` | bigint | Y | FK | |
| `item_role` | varchar(20) | N |  | |
| `quantity` | int | N |  | |
| `unit_price` | decimal(10,2) | N |  | |
| `promotion_id` | bigint | Y | FK | |
| `created_at` | datetime2 | N |  | |
| `updated_at` | datetime2 | N |  | |
| `discount_rate` | decimal(5,4) | N |  | |
| `discount_amount` | decimal(10,2) | N |  | |

外键：`order_id -> SalesOrder.order_id`；`parent_order_item_id -> SalesOrderItem.order_item_id`；`product_id -> Product.product_id`；`promotion_id -> Promotion.promotion_id`

### Payment

订单支付与退款：方式、实付、状态、退款额、第三方流水号。

| 字段 | 类型 | 空 | 键 | 说明 |
| --- | --- | --- | --- | --- |
| `payment_id` | bigint | N | PK | |
| `order_id` | bigint | N | FK | |
| `payment_method` | varchar(20) | N |  | |
| `paid_amount` | decimal(10,2) | N |  | |
| `payment_status` | varchar(20) | N |  | |
| `paid_at` | datetime2 | N |  | |
| `refunded_amount` | decimal(10,2) | N |  | |
| `refunded_at` | datetime2 | Y |  | |
| `third_party_txn_no` | varchar(100) | Y |  | |
| `created_at` | datetime2 | N |  | |
| `updated_at` | datetime2 | N |  | |

外键：`order_id -> SalesOrder.order_id`

### Delivery

外送订单的配送头：骑手、配送状态、取货/送达时间。

| 字段 | 类型 | 空 | 键 | 说明 |
| --- | --- | --- | --- | --- |
| `delivery_id` | bigint | N | PK | |
| `order_id` | bigint | N | FK | |
| `rider_employee_id` | bigint | Y | FK | |
| `delivery_status` | varchar(20) | N |  | |
| `picked_up_at` | datetime2 | Y |  | |
| `delivered_at` | datetime2 | Y |  | |
| `created_at` | datetime2 | N |  | |
| `updated_at` | datetime2 | N |  | |

外键：`order_id -> SalesOrder.order_id`；`rider_employee_id -> EmployeeAccount.employee_id`

### PointLedger

顾客积分流水：订单快照金额、倍率、积分增量、状态、生效时间。

| 字段 | 类型 | 空 | 键 | 说明 |
| --- | --- | --- | --- | --- |
| `point_ledger_id` | bigint | N | PK | |
| `order_id` | bigint | N | FK | |
| `customer_id` | bigint | N | FK | |
| `paid_amount_snapshot` | decimal(10,2) | N |  | |
| `point_multiplier_snapshot` | decimal(5,2) | N |  | |
| `point_delta` | int | N |  | |
| `ledger_status` | varchar(20) | N |  | |
| `created_at` | datetime2 | N |  | |
| `effective_at` | datetime2 | Y |  | |

外键：`customer_id -> Customer.customer_id`；`order_id -> SalesOrder.order_id`

### Inventory

原料库存：现有量、锁定量（可售量=现有-锁定）。

| 字段 | 类型 | 空 | 键 | 说明 |
| --- | --- | --- | --- | --- |
| `ingredient_id` | bigint | N | PK FK | |
| `on_hand_qty` | decimal(12,3) | N |  | |
| `locked_qty` | decimal(12,3) | N |  | |
| `updated_at` | datetime2 | N |  | |

外键：`ingredient_id -> Ingredient.ingredient_id`

### InventoryMovement

库存流水：LOCK/RELEASE/CONSUME/ADJUSTMENT/RECEIPT 等变化及业务引用。

| 字段 | 类型 | 空 | 键 | 说明 |
| --- | --- | --- | --- | --- |
| `inventory_movement_id` | bigint | N | PK | |
| `ingredient_id` | bigint | N | FK | |
| `movement_type` | varchar(20) | N |  | |
| `on_hand_delta` | decimal(12,3) | N |  | |
| `locked_delta` | decimal(12,3) | N |  | |
| `reference_type` | varchar(20) | N |  | |
| `reference_id` | bigint | Y |  | |
| `moved_at` | datetime2 | N |  | |

外键：`ingredient_id -> Inventory.ingredient_id`

### InventoryAudit

库存行级审计：每次数量变化的前后值、变化量、操作人、时间。

| 字段 | 类型 | 空 | 键 | 说明 |
| --- | --- | --- | --- | --- |
| `inventory_audit_id` | bigint | N | PK | |
| `ingredient_id` | bigint | N | FK | |
| `before_on_hand` | decimal(12,3) | Y |  | |
| `after_on_hand` | decimal(12,3) | Y |  | |
| `delta_on_hand` | decimal(12,3) | N |  | |
| `before_locked` | decimal(12,3) | Y |  | |
| `after_locked` | decimal(12,3) | Y |  | |
| `delta_locked` | decimal(12,3) | N |  | |
| `operation_type` | varchar(10) | N |  | |
| `operated_by` | varchar(128) | N |  | |
| `employee_id` | bigint | Y | FK | |
| `operated_at` | datetime2 | N |  | |

外键：`employee_id -> EmployeeAccount.employee_id`；`ingredient_id -> Inventory.ingredient_id`

### ReplenishmentSuggestion

补货建议：当前量、建议量、状态及提交/审批/驳回人。

| 字段 | 类型 | 空 | 键 | 说明 |
| --- | --- | --- | --- | --- |
| `replenishment_suggestion_id` | bigint | N | PK | |
| `ingredient_id` | bigint | N | FK | |
| `current_qty` | decimal(12,3) | N |  | |
| `suggested_qty` | decimal(12,3) | N |  | |
| `suggestion_status` | varchar(20) | N |  | |
| `created_by_employee_id` | bigint | N | FK | |
| `submitted_by_employee_id` | bigint | Y | FK | |
| `approved_by_employee_id` | bigint | Y | FK | |
| `rejected_by_employee_id` | bigint | Y | FK | |

外键：`approved_by_employee_id -> EmployeeAccount.employee_id`；`created_by_employee_id -> EmployeeAccount.employee_id`；`ingredient_id -> Ingredient.ingredient_id`；`rejected_by_employee_id -> EmployeeAccount.employee_id`；`submitted_by_employee_id -> EmployeeAccount.employee_id`

### PurchaseOrder

采购单头：编号、关联补货建议、状态、审批人/时间。

| 字段 | 类型 | 空 | 键 | 说明 |
| --- | --- | --- | --- | --- |
| `purchase_order_id` | bigint | N | PK | |
| `purchase_order_no` | varchar(20) | N |  | |
| `replenishment_suggestion_id` | bigint | N | FK | |
| `purchase_status` | varchar(20) | N |  | |
| `approved_by_employee_id` | bigint | Y | FK | |
| `approved_at` | datetime2 | Y |  | |

外键：`approved_by_employee_id -> EmployeeAccount.employee_id`；`replenishment_suggestion_id -> ReplenishmentSuggestion.replenishment_suggestion_id`

### PurchaseOrderItem

采购单明细：原料、订购量、已收量。

| 字段 | 类型 | 空 | 键 | 说明 |
| --- | --- | --- | --- | --- |
| `purchase_order_id` | bigint | N | PK FK | |
| `ingredient_id` | bigint | N | PK FK | |
| `ordered_qty` | decimal(12,3) | N |  | |
| `received_qty` | decimal(12,3) | N |  | |

外键：`ingredient_id -> Ingredient.ingredient_id`；`purchase_order_id -> PurchaseOrder.purchase_order_id`

### EmployeeAccount

员工数据库身份与岗位：数据库用户名、登录名、岗位码、状态。

| 字段 | 类型 | 空 | 键 | 说明 |
| --- | --- | --- | --- | --- |
| `employee_id` | bigint | N | PK | |
| `database_user_name` | varchar(128) | N |  | |
| `login_name` | varchar(128) | N |  | |
| `employee_name` | nvarchar(100) | N |  | |
| `job_code` | varchar(20) | N |  | |
| `status` | varchar(20) | N |  | |
### BusinessRole

业务角色字典：店长、值班经理、收银员等角色码。

| 字段 | 类型 | 空 | 键 | 说明 |
| --- | --- | --- | --- | --- |
| `business_role_id` | bigint | N | PK | |
| `role_code` | varchar(20) | N |  | |
| `role_name` | nvarchar(100) | N |  | |
| `status` | varchar(20) | N |  | |
### EmployeeBusinessRole

员工与业务角色的多对多映射及分配人/时间。

| 字段 | 类型 | 空 | 键 | 说明 |
| --- | --- | --- | --- | --- |
| `employee_id` | bigint | N | PK FK | |
| `business_role_id` | bigint | N | PK FK | |
| `assigned_by_employee_id` | bigint | N | FK | |
| `assigned_at` | datetime2 | N |  | |

外键：`assigned_by_employee_id -> EmployeeAccount.employee_id`；`business_role_id -> BusinessRole.business_role_id`；`employee_id -> EmployeeAccount.employee_id`

### Permission

权限码目录：过程/视图/表对象与授权名称。

| 字段 | 类型 | 空 | 键 | 说明 |
| --- | --- | --- | --- | --- |
| `permission_code` | varchar(50) | N | PK | |
| `permission_name` | nvarchar(200) | N |  | |
### RolePermission

业务角色与权限码映射及状态。

| 字段 | 类型 | 空 | 键 | 说明 |
| --- | --- | --- | --- | --- |
| `business_role_id` | bigint | N | PK FK | |
| `permission_code` | varchar(50) | N | PK FK | |
| `status` | varchar(20) | N |  | |

外键：`business_role_id -> BusinessRole.business_role_id`；`permission_code -> Permission.permission_code`

### AuditLog

业务操作审计：谁对哪个实体做了什么，供权限与敏感操作追溯。

| 字段 | 类型 | 空 | 键 | 说明 |
| --- | --- | --- | --- | --- |
| `audit_log_id` | bigint | N | PK | |
| `employee_id` | bigint | N | FK | |
| `action_name` | varchar(50) | N |  | |
| `entity_name` | varchar(50) | N |  | |
| `entity_id` | bigint | Y |  | |
| `detail_json` | nvarchar(max) | Y |  | |
| `logged_at` | datetime2 | N |  | |

外键：`employee_id -> EmployeeAccount.employee_id`

## 3. 视图

### v_settled_sales_line

已结算销售明细，只含 PICKED_UP/COMPLETED、completed_at 非空、SELLABLE、quantity>0；gross/net 为行毛额/净额。

列：`order_id`、`order_no`、`completed_at`、`product_id`、`product_name`、`category_id`、`quantity`、`gross_amount`、`discount_amount`、`net_amount`

### v_active_product_price

启用商品的当前展示价（标准价或命中促销价）。

列：`product_id`、`product_name`、`product_type`、`category_id`、`category_name`、`base_price`、`effective_price`、`promotion_id`

### v_inventory_available

库存看板：现有量、锁定量、可售量、安全线、低库存标记。

列：`ingredient_id`、`ingredient_name`、`unit_name`、`ingredient_status`、`on_hand_qty`、`locked_qty`、`available_qty`、`safety_stock_qty`、`is_low_stock`、`updated_at`

### v_replenishment_dashboard

补货建议与采购单/收货的看板。

列：`replenishment_suggestion_id`、`ingredient_id`、`ingredient_name`、`unit_name`、`current_qty`、`suggested_qty`、`suggestion_status`、`created_by_employee_id`、`created_by_name`、`submitted_by_employee_id`、`submitted_by_name`、`approved_by_employee_id`、`approved_by_name`、`rejected_by_employee_id`、`rejected_by_name`、`purchase_order_id`、`purchase_order_no`、`purchase_status`、`approved_at`、`ordered_qty`、`received_qty`、`outstanding_qty`

### v_inventory_movement_history

库存流水及原料/业务引用。

列：`inventory_movement_id`、`ingredient_id`、`ingredient_name`、`unit_name`、`movement_type`、`on_hand_delta`、`locked_delta`、`reference_type`、`reference_id`、`reference_no`、`moved_at`

### v_order_detail

订单头与明细、支付的展开视图。

列：`order_id`、`order_no`、`customer_id`、`customer_mobile`、`customer_type`、`fulfillment_method`、`order_status`、`pickup_code`、`ordered_at`、`order_paid_at`、`production_started_at`、`production_finished_at`、`completed_at`、`cancelled_at`、`order_created_at`、`order_updated_at`、`order_item_id`、`item_role`、`parent_order_item_id`、`product_id`、`product_name`、`quantity`、`unit_price`、`promotion_id`、`total_amount`、`payment_id`、`payment_method`、`paid_amount`、`payment_status`、`payment_paid_at`、`refunded_amount`、`refunded_at`

### v_order_inventory_trace

订单销售行到原料库存流水的追溯。

列：`order_id`、`order_no`、`order_item_id`、`item_role`、`sale_product_id`、`sale_product_name`、`combo_child_product_id`、`combo_child_product_name`、`sale_qty`、`ingredient_id`、`ingredient_name`、`unit_name`、`qty_per_sale`、`line_required_qty`、`inventory_movement_id`、`movement_type`、`on_hand_delta`、`locked_delta`、`moved_at`

### v_kitchen_queue

后厨制作队列：订单与待制作商品明细。

列：`order_id`、`order_no`、`ordered_at`、`order_status`、`order_item_id`、`item_role`、`parent_order_item_id`、`product_id`、`product_name`、`quantity`、`customization_note`

### v_pickup_board

待取餐看板：订单号、取餐码、状态、下单时间。

列：`order_no`、`pickup_code`、`order_status`、`ordered_at`

### v_product_bom_detail

商品配方展开：售卖商品、使用商品、原料、用量。

列：`sale_product_id`、`sale_product_name`、`used_product_id`、`used_product_name`、`ingredient_id`、`ingredient_name`、`unit_name`、`qty_per_sale`、`safety_stock_qty`

### v_customer_point_ledger

顾客积分流水及当前积分。

列：`point_ledger_id`、`customer_id`、`customer_mobile`、`customer_type`、`order_id`、`order_no`、`paid_amount_snapshot`、`point_multiplier_snapshot`、`point_delta`、`ledger_status`、`ledger_created_at`、`effective_at`、`current_points`

## 4. 生成 SQL 的硬约束

- 只生成 `SELECT`，不生成/执行任何 DDL、DML、`USE`、存储过程调用或动态 SQL。
- 只用上面出现的表和字段；不确定时明确写“无法根据给定模式回答”，不要编造。
- 说明查询用到哪些表、连接条件、筛选条件和聚合口径。
- 日期和商品条件参数化或使用问题中给出的值，不写死与本问题无关的常量。
- 金额、数量、状态必须按本节口径解释，结果要能用明细数据核对。
