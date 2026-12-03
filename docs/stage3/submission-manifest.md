# 第三阶段提交清单（教学 v2.0）

> 属主：A。用于把仓库里的分域文件整理成教学要求的最终提交物；不复制代码，提交时按本表取用。
> 数据库版本：本仓 `SchemaVersion('v1.1')`；教学称第三阶段 v2.0。题述“四个过程/函数对象”按本项目的 21a/21b/21c 组合交付。

## 1. 顶层 README

直接提交仓库根目录的 [README.md](../../README.md)，它包含对象职责、脚本顺序、测试数据、两个业务事务和并发实验入口。若老师要求单文件，另附本清单和 [测试报告](test-report.md)。

## 2. 代码目录

| 教学文件名 | 本仓文件 | 说明 |
| --- | --- | --- |
| `procedure.sql` | `sql/stage3/21a_master_programmability.sql`、`21b_order_programmability.sql`、`21c_inventory_programmability.sql` | 过程与函数按域拆分；三个文件按此顺序合并即为教学单文件 |
| `function.sql` | 同上中的 `fn_calculate_discount`、`fn_product_sales_summary`、`fn_replenishment_qty` | 函数内联在 21a/21c；无需单独复制 |
| `trigger.sql` | `sql/stage3/22b_order_triggers.sql`、`22c_inventory_triggers.sql` | 订单完成校验、库存审计 |
| `window_query.sql` | `sql/stage3/23a_window_queries.sql`、`23b_window_queries.sql` | 排名/移动平均、累计值 |
| `recursive_query.sql` | `sql/stage3/24b_recursive_query.sql` | 套餐组件递归；已有结构说明 |
| `order_transaction.sql` | `sql/stage3/25b_tx_order_completion.sql` | 制作完成事务，提交/拒绝/回滚 |
| `restock_transaction.sql` | `sql/stage3/25c_tx_replenishment_receipt.sql` | 补货入库事务，提交/拒绝/回滚 |
| 锁等待/隔离/死锁 | `sql/stage3/26a_isolation_experiment.sql`、`26b_order_concurrency.sql`、`26c_lock_deadlock_experiment.sql`；`tests/stage3/c_concurrency/run_c_business_concurrency.py` | A 隔离、B 订单侧/并发购买、C 补货侧锁与死锁 |
| v1.1 结构/权限/入口 | `sql/stage3/20_schema_v1_1.sql`、`27_permissions.sql`、`run_stage3.sql`、`verify_stage3.sql` | 正式迁移与验收入口 |

执行顺序：`20 → 21b → 21a → 21c → 22b → 22c → 27`；`21b` 必须先于 `21a`（内联 TVF 创建时校验视图）。测试数据准备见各脚本头部与 [测试报告](test-report.md)。

## 3. 结果目录

| 教学要求 | 推荐证据 |
| --- | --- |
| 四个过程/函数的正常、异常、错误码调用结果 | `result/stage3/a-28a-2026-11-28.txt`（A 52/0）、`result/stage3/b-formal-acceptance-2026-11-28.txt`、`result/stage3/c-integration-2026-11-28.txt` |
| 触发器单行/多行/拒绝结果 | `result/stage3/b-formal-acceptance-2026-11-28.txt`、`result/stage3/c-integration-2026-11-28.txt` |
| 窗口查询结果（排名、累计、移动平均） | `result/stage3/a-28a-2026-11-28.txt` 与 23a/23b 原始脚本输出 |
| 递归查询根/中间/叶子/不存在 | `result/stage3/b-24b-25b-2026-11-18.txt`、`result/stage3/b-formal-acceptance-2026-11-28.txt` |
| 订单完成事务提交/回滚/重复调用 | `result/stage3/b-24b-25b-2026-11-18.txt`、`result/stage3/b-formal-acceptance-2026-11-28.txt` |
| 补货入库事务提交/回滚/重复收货 | `result/stage3/c-integration-2026-11-28.txt`、`result/stage3/c-transaction-2026-11-18.txt` |
| 并发实验双会话证据 | `result/stage3/a-concurrency-26a-2026-11-25-*.txt`、`result/stage3/b-26b-business-2026-11-25.txt`、`result/stage3/c-business-concurrency-2026-11-25.txt`、`result/stage3/c-concurrency-2026-11-22.txt` |
| 合并验收汇总 | `result/stage3/a-verify-stage3-2026-11-28.txt`（A 主库 123/0）、`result/stage3/c-integration-2026-11-28.txt`（C 一次性库） |
| 页面与终端截图 | `result/stage3/a-stage3-ui/`（A 8 张）、`result/stage3/b-report-draft-2026-12-02/`（B 11 张）、`result/stage3/c-stage3-ui/`（C 6 张） |

原始 `.txt` 由 `.gitattributes` 标为 `-text`，不要用编辑器重写行尾。

## 4. 阶段报告

组级报告应包含：

1. **数据库程序对象**：21a/21b/21c 的过程/函数职责、输入输出、调用关系、异常码；
2. **高级查询**：23a/23b 窗口查询、24b 递归查询的业务问题、关键逻辑和结果验证；
3. **业务事务**：25b 制作完成事务、25c 补货入库事务的边界，提交/回滚如何保证一致性；
4. **并发控制**：26a 脏读/RC/RR、26b 订单侧与 P×6、26c 补货死锁与统一加锁；
5. **组内分工**：[team-division.md](team-division.md)；
6. **证据索引**：[测试报告](test-report.md) 与 `result/stage3/README.md`。

A/B/C 的成员报告和组级报告均已落稿：[A](reports/a-stage3-report.md)、[B](reports/b-stage3-report.md)、[C](reports/c-stage3-report.md)、[组级阶段报告](reports/阶段报告.md)。B 的个人报告及配图已按 B 的回执撤回，提交时以 [B 正式收尾](../../result/stage3/b-closeout-2026-11-28.md) 替代，不引用已删除的 `b-stage3-report.md`。

## 5. 打包注意

- 不提交 `.demo/`、`.env`、桌面 `.docx` 原文、任何明文口令；
- `result/stage3/` 的 `.txt` 保留原始字节；
- 若老师要求单文件代码，可用 `sql/stage3/21a+21b+21c` 合并成 `procedure.sql`/`function.sql`，不要改动 SQL 内容；
- 教学版本名写 v2.0，同时注明本仓数据库版本为 `v1.1`。
- 可用 `python tools/build_stage3_submission.py` 按本清单生成提交目录和 zip；生成物不包含 `.demo/`、`.env` 或口令。
