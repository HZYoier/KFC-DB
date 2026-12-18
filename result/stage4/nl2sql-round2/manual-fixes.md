# 次轮人工修订对照（残留回退，不覆盖模型原始回答）

> 次轮模型原始 `Q??.txt` 原样保留。13 题完全正确；Q05、Q14 出现回退，核心原因与修订如下。完整对比见 [`docs/stage4/nl2sql-analysis.md`](../../../docs/stage4/nl2sql-analysis.md)，实测证据见同目录 `execution-baseline.txt`、`execution-probes.txt`。

| 题 | 次轮模型的回退 | 人工修订 | 修订口径的核对结果 |
| --- | --- | --- | --- |
| Q05 | 把首轮正确的 `AVG(CAST(c.current_points AS DECIMAL(12,2)))` 简化为 `AVG(c.current_points)`。`current_points` 是 `INT`，SQL Server 的 `AVG(int)` 返回整数并截断小数；无顾客组的均值也由首轮 `ISNULL(...,0)` 变为 `NULL`。 | 求均值前转定点小数；保留 `LEFT JOIN ... AND c.status='ACTIVE'` 与 `COUNT(c.customer_id)`；若界面要求数值型零，则 `COALESCE(AVG(CAST(...)),0)`。 | 种子三行均值仍为 28、500、1500；两位普通启用会员积分 28 与 29 的回滚探针，修订口径返回 28.500000（次轮原始 SQL 返回 28），无顾客等级返回 0.000000（次轮为 NULL）。 |
| Q14 | 为“保留空组”把事实表改成 `Ingredient LEFT JOIN InventoryMovement`，对没有流水的原料 5、6 生成 `movement_type=NULL`、合计 0.000 的两行；次轮 15 行，其中仅 13 行是实际“原料×流水类型”。 | 从 `InventoryMovement INNER JOIN Ingredient` 起，按 `ingredient_id, ingredient_name, unit_name, movement_type` 分组，直接 `SUM(on_hand_delta)`、`SUM(locked_delta)`；不连接 `Inventory`，不筛选未要求的启停状态。 | 修订口径返回 13 个实际组合；如原料 1 的 CONSUME(-2,-2)、LOCK(0,3)、RECEIPT(2,0)、RELEASE(0,-1)，与首轮观察组合及次轮前 13 行一致，无 NULL 类型行。 |

## 修订版 SQL（已由首轮同口径查询实测）

```sql
-- Q05：整数积分求平均先转 DECIMAL；无顾客组显示为 0（如允许 NULL 可去掉 COALESCE）
SELECT ml.member_level_id, ml.level_name,
       COUNT(c.customer_id) AS customer_count,
       COALESCE(AVG(CAST(c.current_points AS DECIMAL(12,2))), 0) AS avg_current_points
FROM MemberLevel AS ml
LEFT JOIN Customer AS c
       ON c.member_level_id = ml.member_level_id
      AND c.status = 'ACTIVE'
GROUP BY ml.member_level_id, ml.level_name
ORDER BY ml.member_level_id;

-- Q14：分组维度来自流水事实表自身，不反向左连接制造 NULL 流水类型
SELECT i.ingredient_id, i.ingredient_name, i.unit_name, m.movement_type,
       SUM(m.on_hand_delta) AS total_on_hand_delta,
       SUM(m.locked_delta) AS total_locked_delta
FROM InventoryMovement AS m
INNER JOIN Ingredient AS i ON i.ingredient_id = m.ingredient_id
GROUP BY i.ingredient_id, i.ingredient_name, i.unit_name, m.movement_type
ORDER BY i.ingredient_id ASC, m.movement_type ASC;
```

两段修订逻辑分别与首轮 Q05 的 `CAST + ISNULL` 写法、首轮 Q14 的实际分组口径一致；首轮回滚探针与基线已分别证明 28.500000/无顾客 0 及 13 行实际组合。上述修订版原文又单独执行了一次：基线、Q05 临时两位会员均值探针及回滚复核的实际输出见同目录 `manual-fixes-check.txt`。此文件仅用于人工修订留痕，不替换次轮原始输出，也不构成未运行的第三轮模型结果。
