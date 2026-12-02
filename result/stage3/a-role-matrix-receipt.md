# A 对 v1.1 权限矩阵的人工回执

> 回执人：A；对象：`sql/stage3/27_permissions.sql`、`sql/stage2/13c_inventory_security_regression.sql`（C 于 2026-11-25 定稿）。
> 依据：`docs/stage3/source-requirements.md`、`docs/stage3/test-report.md`、`result/stage3/c-integration-2026-11-28.txt`。本文是人工核对，不替代 C 的 13c 自动断言。

## 结论

**同意当前 v1.1 权限矩阵，供 C 关闭 S3-04 的“A 人工回执待补”一栏。**

- 新增 **6 个权限码、7 行角色映射**，最终 **Permission 64 / RolePermission 78**；
- A 的折扣与销售汇总函数、B 的销售报表/视图、C 的补货函数/审计表都只授给职责角色；
- 没有把 A 的定价/折扣对象开放给收银、厨师、配餐、服务员或骑手；
- 既有订单/支付/库存过程在 ALTER 后沿用原授权，不因新增对象扩大员工权限。

## 逐对象核对

| 对象 | 类型 | 授权角色 | A 的判断 |
| --- | --- | --- | --- |
| `sp_sales_report` | 过程 | `store_manager` | 销售统计是店长职责；收银/其他岗位不应调用 |
| `v_settled_sales_line` | 视图 | `store_manager` | 已结算销售明细含金额/折扣，只给店长 |
| `fn_calculate_discount` | 表值函数 | `store_manager` | 折扣规则是 A 域定价能力；下单过程走所有权链内部调用，不需要给收银直接权限 |
| `fn_product_sales_summary` | 表值函数 | `store_manager` | 商品销售汇总用于经营分析 |
| `fn_replenishment_qty` | 标量函数 | `store_manager`、`shift_manager` | 补货建议由店长审批、值班经理建单，二者都需要 |
| `InventoryAudit` | 表 | `store_manager` | 审计只读，店长查看；写由触发器经所有权链完成 |

## 与 A 域边界的核对

- `app/reports/` 只调用 `sp_sales_report` 与 `fn_product_sales_summary`，不读基表、不在 Python 汇总；
- 顾客端 `cust_app` 的四个顾客过程仍是独立显式 GRANT，不进入 `Permission`/`RolePermission`；
- 13c 的 15 条断言在 C 的正式 v1.1 一次性库通过，包含 Permission/映射/实际 GRANT 三方一致、`cust_app` 四过程边界、普通岗位 229；
- 第二阶段 `regression` 在 v1.0/v1.1 各 38/0，13c 各 15/0（见 `result/stage3/c-integration-2026-11-28.txt`）。

## 保留意见

- `27_permissions.sql` 的 6/7 是最终口径；此前 F-04 的 12/19 已按 S3-04 订正，不再引用旧预估；
- 权限矩阵的复核以 C 的 13c 自动断言和本回执为准；若以后新增对象，必须先改 27/13c 再改角色矩阵。
