# 第 14 周 NL2SQL 库存域复核

成员 C 复核，2026-12-09。题单和模式来自 `75bbe2e`，一次性库按仓库正式入口部署到 `SchemaVersion('v1.1')`。供 A 汇总 Q11–Q14，校对首轮和第二轮生成 SQL。

## 首轮差异与归因

| 题目 | 源码及活库对照 | 首轮判定 |
| --- | --- | --- |
| Q11 低于安全库存 | `v_inventory_available.available_qty = on_hand_qty - locked_qty`，视图的 `is_low_stock` 和页面低库存标记却按 `on_hand_qty < safety_stock_qty`。现有 12、锁定 5、安全线 10 时，按可售量缺 3，看板标记为 0 | 题面与核对方法口径冲突。直接用 `is_low_stock = 1` 会漏掉因锁库跌破安全线的原料 |
| Q12 待处理补货建议 | `PENDING` 待提交，`SUBMITTED` 待审批。`APPROVED` 已生成采购单。看板的 `current_qty` 来自建议记录，样例中记录值为 12，同期可售量为 7 | 预期和源码一致，题面可补上状态枚举及“建议记录的当前量” |
| Q13 采购订购、已收、未收 | 明细约束保证 `0 <= received_qty <= ordered_qty`，部分收货的样例为 10 / 4 / 6，收齐种子单的未收量为 0 | 预期和源码一致。若从补货看板交叉核对，先限定有采购单的记录，未生成采购单时未收量为 NULL |
| Q14 流水汇总 | `09c` 期初库存直接写入 `Inventory`。两笔收货 1 和 3 汇总为现有量变动 +4、锁定量变动 0；加上期初 100 后现有量为 104 | 题面可直接聚合流水，核对方法须把期初量加回。按订单追溯视图聚合会有明细连接放大风险 |

## 建议 A 采用的题面与判分口径

- **Q11** 改为「列出可售量低于安全线的原料及缺口」。用 `available_qty < safety_stock_qty`，缺口取 `safety_stock_qty - available_qty`。按库存视图的可售量和安全线两列核对，同时覆盖锁库、恰好等于安全线、缺库存行三个场景。缺库存行沿用视图补零口径。若 A 选择改为复现看板标记，题面和缺口公式一起改为现有量口径。
- **Q12** 「列出待提交和待审批的补货建议，显示原料、建议记录中的当前量和建议量」。用 `suggestion_status IN ('PENDING', 'SUBMITTED')`，按建议 ID 核对。已审批、已驳回、已关闭均排除。
- **Q13** 按采购单 ID 汇总明细的 `ordered_qty`、`received_qty`、`ordered_qty - received_qty`。保留已收齐的单据，避免关联收货流水后重复累计订购量。用部分收货和收齐两种状态核对。
- **Q14** 按 `ingredient_id, movement_type` 分组并分别累加有符号的 `on_hand_delta` 和 `locked_delta`。与 `v_inventory_movement_history` 对照时保留原料粒度。重建库存时按原料将各类型变动再合计，现有量加期初，锁定量按从零开始的完整流水累计。

源码入口见 [07c 库存视图](../../sql/stage1/07c_inventory_views_queries.sql)、[06 补货与收货逻辑](../../sql/stage1/06_inventory_constraints_crud.sql)及 [09c 期初种子](../../sql/stage1/09c_inventory_opening_seed_data.sql)。

## 复跑与终轮输出

按 [第三阶段正式 v1.1 复跑](../../result/stage3/README.md#正式-v11-复跑) 部署一次性库。保持原始销售种子，完成阶段迁移后执行 C 域[对照脚本](../../result/stage4/c-nl2sql-inventory-check.sql)。脚本在回滚事务里准备样例，执行实际审批与收货过程，并检查夹具已回滚。模型生成的两轮 SQL 由 A 单独执行与统计。

从仓库根目录运行，`-d` 指向本轮创建的一次性库。

```powershell
sqlcmd -S '.\SQLEXPRESS' -E -C -f 65001 -b -I -d KFC_DB -i 'result/stage4/c-nl2sql-inventory-check.sql'
```

基线验证中 v1.0 和 v1.1 回归各 38/0，第三阶段三域合并 123/0。首轮夹具用条件聚合定位原料时出现 NULL 消除提示，终轮按夹具原料名称逐项查找，重新部署后复跑。

```text
FIXTURE: ready
PASS Q11: stock 12 - 5 = 7, shortage 3, dashboard flag 0; equal excluded; missing stock shortage 10.
PASS Q12: PENDING (12,3), SUBMITTED (10,5), APPROVED excluded.
PASS Q13: partial order (10,4,6); closed seed order has outstanding 0.
PASS Q14: two receipts roll up to (4,0); opening 100 + 4 = stock 104.
RESULT: pass=4 fail=0
```

对照脚本 SHA-256 为 `a104bcc6eaee6419579213a5facec745a57192921fb0ede628e740b1ea283a2a`。

## 2026-12-18 两轮实测

按 6dc9777 的原始 SQL 复跑。首轮 Q11 漏报停用原料的 10 单位缺口，次轮已修复。Q12、Q13 两轮符合种子口径。Q14 首轮 13 行，次轮多出原料 5、6 的空类型行。与 A 判分一致，详见[复跑记录](../../result/stage4/c-receipt/README.md)。
