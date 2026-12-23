# 成员 C 第 17 周补货与联调记录

2026-12-18，SQL Server Express，拉取基线 6dc9777。依据组内计划 §6，未单独核对第 17 周讲解原件。部署脚本 [33](../../../sql/stage4/33_restock_transaction.sql) 从 v1.2 单独升级到 v1.3，保留已有写回入口。

2026-12-23 更新：A 已修正下述训练问题，B 已交付数据。最新结果见[六款商品联调验收](live-replay.md)，下文保留 12 月 18 日历史记录。

## 首轮差异和归因

- 原先按商品取最新值的视图允许同一天出现不同 run_id。直接加总会把旧批共享原料带进新批。第一轮收货测试 8/0，但未覆盖预测后库存已变化的情况。
- A 两轮 Q11–Q14 基线分别返回 0/0/1/13、0/0/1/15 行。首轮 Q11 对停用原料漏报，次轮 Q14 给原料 5、6 各添了一条 NULL 类型。其余实际流水组合的数量合计与原表一致。
- A 的训练脚本用 90 天固定样例写回成功。另用 3 天数据加 --write，退出码 1，提示历史不足 6 天，c17-short 运行数为 0。异常分支未调用失败写回。脚本还在保存 raw_qty 前截负，测试集只输出汇总指标。已列为 A 交接项，未修改其代码。

## 修正和接口

每次回放处理一个原料。传入目标日、原料 ID 和完整商品 ID 数组。过程按商品取当日最新成功批，要求与请求集合完全一致。失败运行不遮盖旧成功批，局部成功重跑导致混批时拒绝。补充核对实时配方、可售量、安全线、单位和启用状态，增加可售量变化测试。拒绝后应重新预测，不回退人工值。

沿用 25c 的值班经理和店长测试身份，串行化事务内创建、提交、审批、全量收货。只供管理员在教学库回放。模型角色可写预测，实测无回放执行权。零建议只记录 SKIPPED。相同运行、原料只能成功入库一次。失败先回滚、还原身份，再另写 FAILED 并抛出原错。无匹配运行时 run_id 为空，混批时记录候选最大 ID。连接须自动提交，日期、原料及范围不能为空。前置调用错误不进入反馈。

```sql
EXEC dbo.sp_replay_prediction_receipt '20261218',1,N'[1,5]';
SELECT f.feedback_id,f.prediction_date,f.product_scope,f.run_id,r.dataset_version,
       f.ingredient_id,f.suggested_qty,f.actual_qty,f.before_qty,f.after_qty,
       f.status,f.executed_at,f.reason,o.replenishment_suggestion_id,
       o.purchase_order_id,o.purchase_status,m.inventory_movement_id,m.on_hand_delta
FROM dbo.ReplenishmentFeedback f
LEFT JOIN dbo.prediction_run r ON r.run_id=f.run_id
LEFT JOIN dbo.PurchaseOrder o ON o.purchase_order_id=f.purchase_order_id
LEFT JOIN dbo.InventoryMovement m ON m.reference_type='PURCHASE_ORDER'
    AND m.reference_id=o.purchase_order_id AND m.ingredient_id=f.ingredient_id
ORDER BY f.feedback_id;
```

## 终轮复跑

以下两条链各自从空实例开始，按[写回记录](../c-prediction/README.md)定义 Invoke-KfcSql 并执行 run_all、capture_baseline、run_migration、run_stage3、run_stage4，再执行 33。均从仓库根目录运行，仅用于一次性库。各链结束核对创建时间后清理。

```powershell
Invoke-KfcSql 'sql/stage4/33_restock_transaction.sql'
$py='D:\Miniconda\envs\py_env3.11\python.exe'
# 链一
Invoke-KfcSql 'tests/stage4/c_prediction.sql' @('-d','KFC_DB')
Invoke-KfcSql 'result/stage4/c-nl2sql-inventory-check.sql' @('-d','KFC_DB')
& $py result/stage4/c-receipt/check_rounds.py
Invoke-KfcSql 'tests/stage4/c_restock.sql' @('-d','KFC_DB')
Invoke-KfcSql 'sql/stage3/verify_stage3.sql'
```

check_rounds.py 需要本地 Git 历史含 6dc9777。只执行与人工检查过的版本一致的 SQL。10 项通过表示复现了 8 个基线结果和 2 个探针，包括已知错误。

```text
RESULT: pass=1 fail=0 (v1.3)
RESULT: pass=9 fail=0
RESULT: pass=4 fail=0
round 1: rows=[0, 0, 1, 13]
round 2: rows=[0, 0, 1, 15]
round 1: inactive shortages=[]
round 2: inactive shortages=[10]
RESULT: pass=10 fail=0
RESULT: pass=9 fail=0
RESULT: stage3-regression suites=10 pass=123 fail=0 (28a 52 + 28b 8 + 28c 63)
```

部署及断言退出码均为 0。结构摘要匹配 v1.3。收货后强制报错，采购、建议、流水和两类审计行数不变，库存保持 40，失败反馈保留。正常重试从 40 到 44，重复收货拒绝，原料 2 保持 398。共 6 次失败、1 次跳过、1 次成功。

链二重新部署到 33 后，使用 A 原脚本和仓库外 CSV。该样例只验证接口，不能替代 B 的数据库数据集。

```powershell
$tmp='D:\DBLab\_kfcdb_tmp'
$lines=@('product_id,sale_date,sold_qty')
foreach ($n in 0..89){foreach($id in 1,5){$lines+="$id,$(([datetime]'2026-09-19').AddDays($n).ToString('yyyy-MM-dd')),$id"}}
Set-Content -LiteralPath "$tmp\c17.csv" -Value $lines -Encoding utf8
& 'D:\Miniconda\envs\py_env3.11\python.exe' tools/train_predict.py --server '.\SQLEXPRESS' --csv "$tmp\c17.csv" --dataset-version c17-smoke --out "$tmp\c17.json" --write
```

执行上方 SQL 回放和查询。固定日销量 1 和 5 得到 1.000000008 和 5.000000041，按现有向上取整规则变为 2 和 6，产生 14 片需求。建议 A 确认浮点误差的处理口径。

```text
writeback run_id=1 status=SUCCESS failure_reason=None
run_id dataset_version status suggested_qty actual_qty before_qty after_qty purchase_order_id
1 c17-smoke RECEIVED 14.000 14.000 40.000 54.000 3
RESULT: pass=1 fail=0
```

## 复跑文件 SHA-256（工作区字节）

```text
BEDE1D87BA4EC12917C69BFE2F533096FE3499484C991E2700A264E3C9212EC8  sql/stage4/33_restock_transaction.sql
4C68750D032C5B875EC93B599EA94EB18096BFD8F69CC15F5B0FE9B6197AD61F  tests/stage4/c_restock.sql
649AD1E098AFDA4B99A65020C60FA6439C097C15C2D55B8AC2E82AE2080C87AB  result/stage4/c-receipt/check_rounds.py
2F519B36CFDD4486DB8C5F415B524E990A72FF1DC922EC0CBE1CB94F396C19B0  tools/train_predict.py
```

## 课程总结草稿（成员 C，供本人确认）

库存实验中，最有帮助的是把失败点放到收货之后。只有同时核对采购单、库存、流水、审计和回滚后留下的反馈，才能判断补货事务是否完整。建议课程在数据集阶段就提供一个含共享原料、锁定库存和局部重跑的小样例，便于三人尽早验证接口和计量单位。

## 第 17 周讲解原文复核与只读回放（2026-12-23）

**首轮差异**　12 月 18 日的示例把收货命令和查询放在同一代码块，直接重跑会再次申请收货。B 的商品用料明细中，同一原料的实际量会出现在多行，按行累计会重复计算。

**修正**　新增 [trace.sql](trace.sql)，按运行、商品用料、反馈分别展示。只读业务表，按采购单与原料汇总收货流水。一条反馈只输出一次。复跑命令与讲解见[第 17 周交接](../../../docs/stage4/c-week17-handoff.md)。SHA-256（CRLF）为 'BA22CEFC91D82FC2A9609690D0DDDE1B104048F046213093212D50FAA9A76024'。

**终轮验证**　从空库按[联调步骤](live-replay.md)复跑，库名改为 KFC_B4_C17TRACE，历史库同步加 _HISTORY 后缀。部署、数据生成、训练、收货与追溯均退出 0。目标日 20261209，运行 1 批，用料 17 行，反馈 7 条。2 次收货、4 次跳过、1 次重复拒绝。反馈验证计数按尝试计算，失败项只核对零实际量、无采购单及原因，回滚完整性另见补货测试。换成 20261210 命中 54971（No feedback for requested date.），20260230 命中 54970（Invalid prediction date.），两次均按预期非零退出。复查仍为 7 条反馈、2 次收货。

```text
RESULT: pass=3 fail=0
writeback run_id=1 status=SUCCESS failure_reason=None
race ['duplicate', 'ok'] received=2 skipped=4 duplicate=1
RESULT: pass=12 fail=0
RESULT: pass=7 fail=0
```
