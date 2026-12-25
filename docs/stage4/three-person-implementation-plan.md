# 第四阶段三人协作实施计划

> 属主：A。依据：2026-12-09 收到的第 14、15 周任务讲解、2026-12-16 收到的第 16 周任务讲解、2026-12-18 收到的第 17 周任务讲解，以及同一份阶段安排里的第 14—17 周周次表。
> 教学阶段版本：**v3.0**；数据库增量覆盖 **v1.2** 预测写回与 **v1.3** 补货回放。
> B 已交付 [日销量数据集与复现步骤](dataset-notes.md)，并完成[训练、预测和补货联调](b-validation.md)。下方变更记录保留当时的进度。
> 第 14、15、16、17 周均已按讲解核对；第 17 周是学期最后一周，含完整项目整合、报告和每位同学的课程总结。

## 1. 阶段目标

第四阶段完成两条链路：

1. **自然语言转 SQL**：给模型提供真实数据库上下文，生成 12—15 个业务问题的 SQL；人工核对、执行，再根据首轮问题修改提示模板，生成第二轮 SQL，比较两轮可执行率和结果正确性。
2. **销量预测驱动补货**：从订单/明细/商品生成近 90 天商品每日销量数据集，按日期划分训练/测试；用简单线性回归预测次日销量，把运行信息、预测结果和建议补货量写回数据库；用最新有效预测替换第三阶段人工填写的补货量，验证预测—建议—实际补货—库存变化可追溯。

## 2. 四周安排

| 周次 | 主题 | 主笔 | 配合 | 本周产出 |
| --- | --- | --- | --- | --- |
| 14 | 自然语言转 SQL | **A** | B/C 各出本域问题 | 模式上下文、12—15 个问题、初版/优化提示模板、调用脚本、两轮 SQL 与分析 |
| 15 | 销量数据集 | **B** | A 提供销售口径；C 提供商品/库存字段 | `feature_dataset.sql`、90 天日销量、训练/测试 CSV、数据说明与质量检查 |
| 16 | 简单线性回归预测 | **A** | C 负责 prediction_run/prediction_result 和写回；B 核对数据 | `train_predict.py`、`prediction_run`、`prediction_result`、次日销量与建议补货量 |
| 17 | 预测驱动补货闭环 | **C** 主笔补货事务/反馈；**A** 收口 README、阶段报告、提交包 | A/B 验证追溯；三人各写课程总结 | 用最新有效预测替换人工值，更新补货事务/反馈，完成项目总结 |

## 3. 第 14 周：自然语言转 SQL（A 主笔）

### 3.1 目标与边界

- 模型只能生成 **SELECT 查询**；不得生成 DDL/DML；所有写操作只在测试库、回滚事务中进行。
- 每个问题必须能回到真实表/字段和业务含义，不能编造表名、字段名或常量。
- 模型生成的 SQL 一律先人工检查，再执行；不能把“模型生成了”当成“结果正确”。

### 3.2 交付文件

| 文件 | 内容 |
| --- | --- |
| `docs/stage4/schema-context.md` | 实际表名、字段、类型、主外键、字段业务含义、SQL Server 版本；删除口令/密钥 |
| `docs/stage4/questions.md` | 12—15 个问题，标注简单/中等/复杂、涉及表、预期业务含义、核对方法 |
| `docs/stage4/prompt-v1.md` | 初版提示：SQL Server 语法、只生成查询、字段必须来自模式、说明表和关键条件 |
| `docs/stage4/prompt-v2.md` | 按首轮问题归纳后修改的提示模板 |
| `tools/nl2sql.py` | 调用脚本；模型名/版本/运行时间记录在结果中；API key 只从环境变量读 |
| `result/stage4/nl2sql-round1/` | 每题原始 SQL、执行情况、人工修改、结果核对 |
| `result/stage4/nl2sql-round2/` | 同一批问题用优化模板重新生成的 SQL 与执行结果 |
| `docs/stage4/nl2sql-analysis.md` | 两轮对比、问题类型统计、正确数、重点分析“首轮对、修改后错”的语句 |

### 3.3 问题范围

A 汇总 12—15 个问题；B/C 各交 3—5 个本域问题：

- A：商品销售排名、会员折扣、指定日期销售汇总、分类销售、复购/顾客消费；
- B：订单状态分布、支付方式、自取/外送、套餐销售、订单完成时间；
- C：库存低于安全线、补货建议、采购收货、库存周转、审计记录。

每题必须有预期核对方法，优先用已知种子/测试数据验证。

### 3.4 两轮流程

1. 写 `schema-context.md`，只放结构与业务说明，不放凭据；
2. 写 `questions.md` 和 `prompt-v1.md`；
3. 调 `nl2sql.py` 生成首轮 SQL，保存原始输出；
4. 逐题检查表名、字段、连接、筛选、聚合、GROUP BY、日期边界；在测试库执行，写语句回滚；
5. 按错误类型归纳：字段/表名错误、连接遗漏、聚合错误、日期边界、SQL Server 语法、重复结果；
6. 改 `prompt-v2.md`，用同一批问题生成第二轮；
7. 逐题比较两轮 SQL、执行结果和正确性；统计可执行数、结果正确数；
8. 写 `nl2sql-analysis.md`，重点解释提示调整为什么有效/无效。

### 3.5 验收

- 12—15 个问题无遗漏，覆盖单表、连接、分组、排序、日期、子查询；
- 两轮 SQL 都有原始文件；首轮/第二轮可执行数与正确数有明确统计；
- 至少 3 个代表性问题的两轮差异有解释；
- 不提交 API key、连接口令或模型密钥。

## 4. 第 15 周：销量数据集（B 主笔）

### 4.1 口径（B 主笔，A 确认）

- **预测对象**：商品次日销量，单位为件；
- **计入订单**：自取 `PICKED_UP`、外送 `COMPLETED`，`completed_at IS NOT NULL`；
- **明细范围**：`item_role = 'SELLABLE'`、`quantity > 0`，组件行不计销量；
- **商品范围**：有历史销售的启用商品；停用商品是否保留历史由 B 在数据说明中写清；
- **日期范围**：最近 90 天，按 `completed_at` 的日期；
- **目标列**：`sold_qty` 按明细数量求和，不使用订单数或金额替代。

### 4.2 数据集要求

- 一个商品一天一行；没有销售的日期补 `sold_qty = 0`；
- 用日历表/递归/数字表生成完整日期，再 `LEFT JOIN` 销售日汇总；
- 特征可包含：商品、日期、星期、是否周末、是否节假日、`sold_qty`；
- 按日期先后划分训练/测试，**不得随机打乱**；建议前 70—80% 训练、后 20—30% 测试；
- 输出完整数据集、训练集、测试集；CSV 之外保留 SQL 生成脚本。

### 4.3 交付文件

| 文件 | 内容 |
| --- | --- |
| `sql/stage4/feature_dataset.sql` | 从订单/明细/商品/库存生成完整日销量，补零并输出训练/测试标记；同时把数据集保存到数据库表 `dbo.Stage4DailySales`（B 的 `30b_daily_sales.sql` 在 v1.1 后、v1.2 前建表），供第 16 周从数据库读取 |
| `result/stage4/dataset/` | 完整 CSV、train/test CSV、行数与日期范围检查 |
| `docs/stage4/dataset-notes.md` | 起止日期、订单状态、销量定义、商品范围、字段说明、划分方式、节假日安排和版本标识 |

### 4.4 验收

- 一商品一天一行，日期连续；
- 无销售日确实为 0，不是漏行；
- 训练集日期全部早于测试集，不能随机拆分；
- 总量与直接按视图汇总能对上；
- A 确认销售口径，C 确认商品/库存字段。

## 5. 第 16 周：简单线性回归预测（A 主笔，C 落地写回）

第 16 周讲解已收到；第四阶段数据库增量为 v1.2，C 的写回接口已交付。

- **A**：`train_predict.py`，从数据库读取第 15 周的日销量与日期/周末/节假日特征；按商品训练线性回归，预测次日销量；计算预测值和建议补货量并调用 C 的写回入口；记录测试集实际值/预测值、模型参数和运行结果。
- **C**：`prediction_run`、`prediction_result` 表及写回过程/权限；提供运行入口和失败状态记录；保证输出写回数据库、运行可追溯。
- **B**：核对输入数据集（商品/日期/销量/特征）、训练/测试时间边界和预测结果按商品追溯。

### 5.1 输入与特征

- 数据从数据库读取，不能只依赖 CSV；数据范围、统计口径和数据集版本要在 `prediction_run` 中记录。
- 按商品建立模型；特征可用星期、周末/节假日标记、前几日销量、近期平均销量；**训练和预测都不得使用预测日期之后的数据**，次日销量不能作为特征。
- 测试集按时间保留，不能先用全部数据拟合再评价；样本不足、缺失或异常值要说明处理和局限。

### 5.2 次日预测与补货量

- 预测日期是已知的次日日期；`prediction_result.raw_qty` 保存模型原值（允许小数/负数），`predicted_qty = max(raw_qty, 0)`，`rounded_qty = CEILING(predicted_qty)` 取整为件。
- C 的写回过程按 `v_product_bom_detail` 把商品预测展开到原料：某原料的 `demand_qty = SUM(rounded_qty * qty_per_sale)`；`suggested_qty = max(0, demand_qty + safety_stock_qty - available_qty)`。`safety_stock_qty` 取 `Ingredient.safety_stock_qty`，`available_qty` 取 `v_inventory_available.available_qty`（现有量 − 锁定量，锁定量不能再用一次）。
- 因此建议量是**按原料存储**的 `prediction_suggestion`，不能按商品重复累计；A 的脚本传商品 `raw_qty`，C 的 `sp_write_prediction` 负责展开、取整后的需求和原料建议，A 仍可按 C 的 `prediction_usage`/`prediction_suggestion` 复算核对。
- 安全库存的设定方式、原值、非负预测值、取整件数和原料建议量都要能区分和追溯。

### 5.3 写回与运行记录（C 的接口已于 2026-12-16 交付）

`prediction_run` 记录 `run_id`、`run_time`、`prediction_date`、`train_start/train_end`、`dataset_version`、`model_name/model_version`、`status`（`SUCCESS/FAILED`）、`failure_reason`；`prediction_result` 记录 `run_id/product_id/raw_qty` 及计算列 `predicted_qty/rounded_qty`；`prediction_usage` 保存当次配方用量；`prediction_suggestion` 按原料保存需求、安全线、可售量和建议量。

- A 使用专用连接（`autocommit=True`，`prediction_writer` 角色）调用 `dbo.sp_write_prediction`：`@prediction_date`、`@train_start`、`@train_end`、`@dataset_version`、`@model_name`、`@model_version`、`@expected_count`、`@results`（JSON 数组，每商品 `{product_id, raw_qty}`）、可选 `@failure_reason`、输出 `@run_id`。过程返回 `run_id/status/failure_reason`。
- 训练或预测失败时也要调用该入口：`@expected_count=0`、`@results=NULL`、传非空 `@failure_reason`，保留 FAILED 运行元数据；连接失败/外层事务等未能登记的情况由 A 记录。
- 每次调用追加新 `run_id`；再次运行不覆盖旧记录；成功记录取 `v_latest_prediction` 时只按商品/预测日取最新成功 `run_id`，跨批次不能直接相加。
- `prediction_writer` 角色只负责写回/读取预测数据，不修改员工角色；部署不创建登录，A 使用本机临时测试登录绑定该角色，口令不入仓库。

文件：`tools/train_predict.py`（A）、`sql/stage4/31_prediction_schema.sql`、`32_prediction_writeback.sql`、`run_stage4.sql`（C）、`docs/stage4/c-prediction-writeback.md`（C 接口说明）、`result/stage4/prediction/`。

## 6. 第 17 周：预测驱动补货闭环（C 主笔，A 收口项目材料）

第 17 周讲解已收到。目标是用**最新有效预测**替换第三阶段人工填写的模拟值，更新补货事务、补货入库与反馈；同时回放自然语言转 SQL 和预测补货两条流程，完成整个学期项目与报告。

### 6.1 “最新有效预测”的判定

一次补货只能使用同一批、覆盖完整的成功预测，不能把失败、过期或残缺的结果拼起来：

1. `prediction_run.status = 'SUCCESS'` 且 `failure_reason IS NULL`；
2. `prediction_date` 等于本次补货要求的预测日期；日期早于要求即过期，晚于要求也不适用；
3. 本次补货涉及的商品在该 `run_id` 的 `prediction_result` 中全部有结果，且 `prediction_usage` 有对应原料、`prediction_suggestion` 有原料建议；
4. 同一商品只取最新成功 `run_id`；但组成一次补货的所有商品必须来自**同一个 run_id**，不能直接对 `v_latest_prediction` 做跨批次相加；
5. 没有同时满足以上条件的预测时，预测补货路径**拒绝并记录原因**，不使用失败/过期/不完整结果，也不静默回退人工模拟值（人工值仅保留为第三阶段历史路径，不参与预测补货）。

### 6.2 补货事务与补货入库（C）

- 修改/扩展补货事务，从 `prediction_result`、`prediction_usage`、`prediction_suggestion` 读取商品预测销量、原料需求和建议量，不再使用页面人工填写的 `suggested_qty`；
- 保留 `prediction_run.run_id`（及 `prediction_date`、`dataset_version`）作为本次补货依据，后续可按 run 追溯到预测、配方用量和原料建议；
- 补货入库事务内检查原料/商品存在、建议数量有效（非负；建议为 0 不生成实际补货单/数量）、状态与库存；按业务规则写补货记录/采购或入库记录、更新库存并写流水；成功统一提交；
- 任一环节失败整体回滚：不能出现“有补货记录但库存未更新”或“库存更新但无补货记录”；
- 提交与回滚路径都要留证；事务内不得把失败反馈当作会永久保存的记录。

### 6.3 补货反馈（C）

建立/使用补货反馈记录（建议表名 `ReplenishmentFeedback`，C 定 schema），至少关联：`run_id`、预测日期、原料/商品、建议量、实际补货量、补货前/后库存或库存变化、执行状态、执行时间、差异原因。

- 成功提交后，反馈记录与补货记录、库存变化能按 run/原料对应；
- 失败回滚后，失败反馈要在**回滚之后的独立操作**里持久化，不能依赖随事务回滚的写入；
- 人工调整/实际量与建议量的差异要说明原因（如供应限制、整批换算、人工确认）。

### 6.4 回放与全学期总结

- 回放 NL2SQL：模式上下文、12—15 个问题、初版/优化版提示、两轮 SQL 与结果分析；
- 回放预测补货：数据集 → 训练/预测 → `prediction_run/prediction_result` → 最新有效预测 → 补货事务/反馈；
- 阶段报告写清设计思路、实验过程、实验总结：NL2SQL 提示模板如何设计/修改及两轮对比；线性回归如何构建数据集、训练、预测并用于补货事务；组内分工；各域验证。

### 6.5 最终交付与个人总结（A 收口，三人配合）

- **README**：环境、依赖、输入输出、目录、脚本顺序、NL2SQL 完整复现步骤、数据集与训练预测代码结构图及完整复现步骤、补货闭环复现步骤；保存阶段报告、组内分工、展示材料与 ai_log；
- **代码目录**：汇总 `procedure.sql`、`function.sql`、`trigger.sql`、`window_query.sql`、`recursive_query.sql`、`order_transaction.sql`、`restock_transaction.sql`、锁等待/隔离/死锁实验脚本，以及第四阶段 NL2SQL/预测/补货脚本；
- **自然语言查询结果目录**：模式上下文、问题清单、初版/优化提示模板、两轮 SQL、执行结果与分析；
- **预测销量代码/结果**：数据集生成脚本、训练/测试数据说明、`train_predict.py`、预测结果与运行记录；
- **阶段报告**：设计思路、实验过程、实验总结，重点说明 NL2SQL 提示改进、线性回归数据集/训练/预测如何用于补货事务、组内分工和 ai_log；
- **每位同学**：一段简短的课程总结（本学期实验心得 + 课程改进建议）；
- 整合本学期实验代码为**一个完整项目**提交；项目过大时按讲解提交到助教邮箱 `weily35@mail2.sysu.edu.cn`（不把大型二进制/凭据放进仓库）。

## 7. 文件属主与目录

| 路径 | 属主 | 说明 |
| --- | --- | --- |
| `docs/stage4/three-person-implementation-plan.md` | A | 本计划 |
| `docs/stage4/schema-context.md`、`questions.md`、`prompt-v1/v2.md`、`nl2sql-analysis.md` | A | 第 14 周 |
| `tools/nl2sql.py` | A | LLM 调用脚本；密钥只读环境变量 |
| `sql/stage4/feature_dataset.sql`、`docs/stage4/dataset-notes.md` | B | 第 15 周；日销量同时落库供第 16 周读取 |
| `tools/train_predict.py`、`result/stage4/prediction/` | A | 第 16 周模型与预测结果；按 `sp_write_prediction` 契约写回 |
| `sql/stage4/31_prediction_schema.sql`、`32_prediction_writeback.sql`、`run_stage4.sql`、`docs/stage4/c-prediction-writeback.md` | C | v1.2 预测表、写回过程/角色、部署入口与接口说明 |
| 第 17 周补货事务、反馈和入库 | C | 新/改补货事务、`ReplenishmentFeedback` 等 schema、按 `run_id` 追溯 |
| 最终 README、阶段报告、提交包 | A | 汇总三阶段代码/文档/证据、NL2SQL 与预测补货复现步骤；B/C 提供域内素材 |
| 每人课程总结 | A/B/C | 各自一段实验心得与课程改进建议 |
| `result/stage4/` | A/B/C | 各域证据，文件名用 `a-/b-/c-` 前缀 |

## 8. 顺序与依赖

1. A 建 `schema-context.md` 和 `questions.md`，B/C 各交本域问题；
2. A 跑第 14 周两轮 SQL；B 同时做第 15 周数据集；
3. A 用第 15 周数据训练/预测；C 先建预测表/写回骨架；
4. C 接第 17 周补货闭环；A/B 做追溯验证；
5. 最后统一 README、报告、AI 记录和提交包。

依赖：第 16 周依赖第 15 周数据集落库；第 17 周依赖第 16 周写回结果和第 3 阶段补货事务。第 14 周可先独立做。

## 9. 验收与风险

- **验收**：第 14 周两轮 SQL 文件与正确数；第 15 周一日一行、无销售补 0、时间划分、数据落库；第 16 周模型不用未来数据、预测非负、原值/整数/建议量可区分、运行与失败可追溯；第 17 周最新有效预测判定、补货提交/回滚、失败反馈、预测—建议—实际补货—库存变化—事务状态可关联；最终 README/阶段报告/提交包/每人课程总结齐全；
- **风险**：LLM 生成不存在的表/字段（用 schema context + 人工核对）；数据集漏日期（用日历表补零）；随机划分（只按日期）；预测值直接覆盖人工值导致不可追溯（保留 run/version）；
- **安全**：API key、数据库口令只放环境变量，不进入仓库、截图、PPT 或结果文件。

## 10. 变更记录

| 日期 | 变更 | 提出人 |
| --- | --- | --- |
| 2026-12-09 | 建立第四阶段计划：按第 14、15 周讲解划分 A/B/C 主笔；第 16、17 周按周次表登记并标待核 | A |
| 2026-12-16 | 收到第 16 周讲解：补齐第 16 周输入/特征、次日预测、补货公式、prediction_run/prediction_result 追溯与失败记录；第 15 周数据集需落库；第 17 周仍待核 | A |
| 2026-12-16 | 接入 C 的预测写回接口：数据库增量 v1.2、`sp_write_prediction`、原料级建议表；A 只传 raw_qty，按接口调用和失败登记 | A / C |
| 2026-12-18 | 收到第 17 周讲解：明确最新有效预测判定、补货事务/入库/反馈、失败回滚后的独立反馈，以及全学期项目总结、README、报告、ai_log、每人课程总结和最终提交要求 | A |
| 2026-12-20 | C 交付 v1.3 教学回放并复核 A 脚本。A 修复 `train_predict.py`：保留负 `raw_qty`、量化前抑制整数附近浮点尾差、输出模型系数与逐日测试实际/预测值、训练失败写 FAILED；在一次性副本对 C 的 v1.2/v1.3 实测成功、负值、失败与回补。主库保持 v1.1；当时待 B 提供日销量表，现已完成（见页首） | A / C |
| 2026-12-25 | B 交付 90 天两套数据/模型与故障联调，C 交付真实六款商品并发回放与交接索引。A 从归档 CSV 独立重跑两套模型逐字节一致，按系数复算 216 条测试记录和 12 个次日值，核对 17 行原料贡献→6 项建议→2 项入库；更新预测证据索引，进入组级报告与提交包收尾 | A |
