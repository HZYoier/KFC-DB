# 成员 A 第三阶段报告

> 成员 A：胡志远。负责主数据、定价与会员，第三阶段的口径、折扣函数、销售汇总、窗口查询、A 域隔离实验和销售报表页。

## 1. 负责范围

A 在第三阶段的工作分四块：

1. **口径与契约**：冻结已结算销售口径、日期闭区间、折扣政策、行级分摊和测试锚点（`sales-semantics.md`）；同步顾客商品目录和查单商品摘要的接口变更。
2. **数据库函数**：`fn_calculate_discount`、`fn_product_sales_summary`（`21a`）。
3. **高级查询**：排名榜与移动平均（`23a`）。
4. **并发与集成**：`26a` 隔离级别实验、`28a` A 域回归、`app/reports/` 销售报表页、app/common 的 543xx 错误映射。

## 2. 设计与实现

### 2.1 折扣函数

`fn_calculate_discount(@customer_id, @order_amount, @category_id = NULL)` 是内联表值函数：

- 会员等级按 `level_name` 取率，不按等级主键硬编码；金卡 0.95、银卡 0.98、其他/停用/未知 1.00；
- 订单金额 ≥ 100 再减 0.02，下限 0.90；
- `discount_amount = ROUND(order_amount * (1-rate), 2)`；NULL 或非正金额返回 1.0000/0.00；
- `@category_id` 是预留参数，当前不参与计算，但表值函数不能省略实参，调用必须写满三位。

**关键取舍**：满减对普通会员/散客同样生效，这一点在冻结时纠正过；测试和 `sales-semantics.md` §2.2 都按 100 元普通会员 `.9800/2.00` 固定。

### 2.2 销售汇总函数

`fn_product_sales_summary(@start_date, @end_date)` 读 B 的 `v_settled_sales_line`，返回商品、销量、净销售额、订单数；日期用 `>= @start AND < DATEADD(DAY,1,@end)`；NULL/倒置返回空集。内联表值函数创建时会校验视图存在，所以执行顺序必须是 `20 → 21b → 21a`。

### 2.3 窗口查询

`23a` 两条：

- 排名：`RANK`、`DENSE_RANK`、`ROW_NUMBER` 同列输出，按净销售额降序，`rank_no <= 10`；
- 移动平均：按商品最近 3 笔 `ROWS BETWEEN 2 PRECEDING AND CURRENT ROW`，同时输出 `window_rows` 说明前两笔只有 1/2 行参与。

两条查询都不减少输入行数；并列语义、窗口帧和行数不变由 `test_23a_windows.sql` 覆盖。

### 2.4 隔离级别实验（26a）

`26a` 用独立实验表模拟库存 P=10（不碰真实 `Inventory`），支持：

- `dirty`：S1 未提交把 P 改 15，S2 用 RU/RC 读；
- `nonrepeat`：S1 在 RC/RR 下两次读，S2 在中间提交 +5。

实测：

| 场景 | 结果 |
| --- | --- |
| 脏读 + RU | S2 第一次读 15，S1 回滚后第二次读 10 |
| 脏读 + RC | S2 等待回滚，两次都读 10 |
| 不可重复读 + RC | S1 两次读 10 / 15 |
| 不可重复读 + RR | S1 两次读 10，S2 的 +5 等 S1 提交 |

真实库存上的订单/补货等待和死锁由 B 的 26b、C 的 26c 覆盖；A 的 26a 不替代它们。

### 2.5 报表页与错误映射

- `app/reports/`：route/service/dao + 模板，只调 `sp_sales_report`，页面不重算金额；`/reports/sales` 由 C 在身份页按 `sp_sales_report` 权限码加入口。
- `app/common/errors.py`：补 C 的 54301–54308 映射（E_INPUT/E_FORBIDDEN/E_NOTFOUND/E_RULE），common 测试仍 18/0。
- 顾客端只做了商品目录和查单商品摘要的接口/页面配合，顾客仍用手机号 + 取餐码，不建立顾客登录。

## 3. 测试与结果

- A 域回归 `28a`：折扣 27 + 汇总 15 + 窗口 10 = **52/0**；
- 主库正式 v1.1：`KFC_DB` 备份后执行 `run_stage3`，64 码/78 行；`28a` 52/0；`verify_stage3` **123/0**；
- A 报表页 fake-DAO 测试 **9/0**；C 的正式应用联调中报表与 TVF 交叉核对通过；
- 26a 四组双会话证据已归档；
- `28a` 的 S-11 原先用最大/最小销售日构造倒置，遇到两笔同日种子会退化成等值区间；已改成 `@end, DATEADD(DAY,-1,@start)`，主库和 C 的原始种子复跑均通过。

## 4. 问题与修正

| 问题 | 处理 |
| --- | --- |
| 内联 TVF 208：21a 早于 21b 创建会报视图不存在 | 冻结运行顺序 `20 → 21b → 21a` |
| TVF 默认参数不能省略（313） | 所有调用写满三位 |
| F-04 原估 12 码/19 行，实际 6 码/7 行 | 按 S3-04 订正 F-04、计划和联调清单为 64/78 |
| 同日种子导致 28a S-11 假倒置 | 修正为严格早于 start 的结束日 |
| B 撤回个人报告，README 旧链接失效 | README 改链 B 正式收尾回执，S3-07 关闭 |

## 5. 局限与后续

- 26a 是独立实验表，不是真实库存行；真实业务等待由 B/C 的 26b/26c 证明；
- 报表页截图和 A 成员报告的配图未在本轮生成；如提交要求图文版，再补基于主库 v1.1 的截图；
- 第四阶段文档尚未到达，后续若调整口径需同步 `sales-semantics.md`、21a、28a。

## 6. 证据

- [A 28a 主库输出](../../../result/stage3/a-28a-2026-11-28.txt)
- [A 主库迁移输出](../../../result/stage3/a-run-stage3-2026-11-28.txt)
- [A 主库合并验收 123/0](../../../result/stage3/a-verify-stage3-2026-11-28.txt)
- [26a 证据目录](../../../result/stage3/)（`a-concurrency-26a-2026-11-25-*.txt`）
- [26a 分析](../../../result/stage3/a-concurrency-26a-analysis.md)
- [25b 审阅](../../../result/stage3/a-review-25b.md)、[24b/28b 审阅](../../../result/stage3/a-review-24b-28b.md)
- [测试汇总](../test-report.md)、[提交清单](../submission-manifest.md)
