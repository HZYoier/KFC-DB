# 第四阶段组内分工

教学提交版本 **v3.0**；数据库增量为 v1.2 预测写回、v1.3 预测驱动补货回放（本机展示主库仍为 v1.1，阶段实验在各自的一次性库复跑）。依据：[第四阶段实施计划](three-person-implementation-plan.md)。三人始终按业务域负责实现，阶段末交叉复核并回填各域证据。

| 成员 | 主责域与实现 | 复核、验证与交接 |
| --- | --- | --- |
| **A** | 第 14 周 NL2SQL：模式上下文、15 题、`prompt-v1/v2`、DeepSeek 调用脚本、两轮生成/复核；第 16 周 `tools/train_predict.py`：纯标准库线性回归、时间切分、次日预测、raw/非负/取整区分、系数与逐日测试输出、写回和失败登记；最终 README、组级报告、提交包 | C 指出脚本三个交接问题后，A 修正并用 12 项单测、一次性库 v1.2/v1.3 副本验证成功/负原值/FAILED/数据库拒绝/回补；B 交付后从两套归档 CSV 独立重跑模型逐字节一致，按系数复算 216 条测试记录、12 个次日值及原料贡献/建议；维护计划、AI log 与最终索引 |
| **B** | 第 15 周销量数据集：`feature_dataset.sql`、`30b_daily_sales.sql`、`week15_history_schema.sql`、生成器/导出/核对脚本；交付两套 90 天×6 商品数据、`dataset-notes.md`；核对销售口径、训练/测试边界、原料追溯，强化订单完成日期约束并做第三阶段回归 | 用 A 脚本产出两套模型归档并逐条复核；真实与模拟数据分库存放；故意注入失败验证回滚和独立反馈；提交 `b-validation.md`、`b-model.json`、`b-trace.csv`、`b-integration.txt`、[个人课程总结](b-course-summary.md)；复核 Q08/Q15 等 NL2SQL 业务结果 |
| **C** | 第 16 周 v1.2：`prediction_run/result/usage/suggestion`、`v_latest_prediction`、`sp_write_prediction`、`prediction_writer`；第 17 周 v1.3：`ReplenishmentFeedback`、`sp_replay_prediction_receipt`、过期/缺失/混批/重复/配方变化/库存变化拒绝、可售反馈；库存域 NL2SQL 复核 | 预测写回 9/0、回放 9/0；真实六款数据从数据库训练到并发收货、反馈与追溯复验；核对 B 两套导出、修对账脚本数据库参数、验证模型角色权限与 v1.3 结构摘要；提交 `c-prediction-writeback.md`、`c-receipt/README.md`、`live-replay.md`、`trace.sql`、`c-week17-handoff.md`、个人总结 |

## 按链路看交付

1. **NL2SQL**：A 设计并执行两轮，15 题全部返回且可执行；严格完全正确首轮 10、次轮 13，次轮仍有 Q05 整数平均截断、Q14 多出 NULL 类型零行，均已人工修订留痕。B 用演示库复核订单/支付/套餐题，C 用库存夹具复核 Q11–Q14，并在 `result/stage4/c-receipt/README.md` 记录与 A 判定一致。详见 [nl2sql-analysis.md](nl2sql-analysis.md)。
2. **数据集**：B 主笔；A 提供已结算/售卖行口径，C 提供商品、BOM 与库存字段并实现独立对账。演示库只有 24 件成交且训练窗全零，所以保留为口径与零基线证据；模拟历史 6000 单、90 天 7745 件用于体现星期/节假日差异和驱动补货，明确标注为合成数据。详见 [dataset-notes.md](dataset-notes.md)、[b-validation.md](b-validation.md)。
3. **模型与写回**：A 训练脚本；C 表、过程、角色；B 用同一脚本在实验库从 `Stage4DailySales` 读取、`--test-days 18 --write` 写回并另题核对。A 再独立从归档 CSV 重算，未改 B/C 产物。详见 [A 复核](../../result/stage4/prediction/README.md)、[C 联调验收](../../result/stage4/c-receipt/live-replay.md)。
4. **补货闭环**：C 主笔事务/反馈；B 注入收货后故障证明五张业务表整体回滚、失败反馈独立保留；C 用两个连接并发收同批鸡腿肉，只有一次成功，另一次独立留失败反馈。A 汇总并复核 B 的 17 行贡献→6 项建议→2 项入库及 C 的最终追溯。详见 [C 交接](c-week17-handoff.md)、[b-integration.txt](../../result/stage4/dataset/b-integration.txt)。

## 协作约束与个人总结

- 三人分别提交，提交属主为各自 GitHub 身份；A 收尾时只署 `HZYoier`，不把工具或 AI 写入提交尾标。真实 API key/数据库口令不入库；桌面讲解原件不提交；合成实验库不写回展示主库。
- 个人总结：[A](a-course-summary.md) · [B](b-course-summary.md) · [C](c-course-summary.md)。AI 辅助过程见 [AI 使用记录](../AI使用记录.md)。
- 最终组级报告：[阶段报告](reports/阶段报告.md)；提交映射与复现：[submission-manifest.md](submission-manifest.md)。
