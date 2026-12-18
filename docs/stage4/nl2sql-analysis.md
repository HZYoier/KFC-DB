# 第 14 周 NL2SQL 两轮生成、执行与复核

> 属主：A。实验日期：2026-12-18。对象库：本机 `localhost` 的 `KFC_DB`，`SchemaVersion = v1.1`（SQL Server 17.0.1000.7）。输入：同一份 [schema-context.md](schema-context.md)、同一份 15 题 [questions.md](questions.md)；变量只有提示模板，首轮 [prompt-v1.md](prompt-v1.md)，次轮 [prompt-v2.md](prompt-v2.md)。

## 1. 实验设置与安全边界

- **生成方式**：[tools/nl2sql.py](../../tools/nl2sql.py) 逐题调用 DeepSeek 的 OpenAI 兼容 `/chat/completions`，provider=`deepseek`，model=`deepseek-chat`，`temperature=0`、`max_tokens=1600`。两轮各 15 题，均 15/15 返回成功，原始回答不修改地保存在 `result/stage4/nl2sql-round1/Q??.txt`、`result/stage4/nl2sql-round2/Q??.txt`。
- **凭据**：真实 key 只在被 `.gitignore` 忽略的本地 `.env.stage4`；脚本只把它放进请求的 `Authorization` 头。对 `docs/stage4`、`result/stage4`、`tools` 的文本产物扫描，未发现 key 内容；`Q??.meta.json` 只记录题干编号、provider、model、时间、模板路径，次轮另记耗时与 token，不记请求头或 key。
- **运行元数据**：首轮使用加 provider 支持后的初版脚本，`.meta.json` 记录 provider/model/开始时间；随后给脚本补了耗时、usage 和“轮次 N 默认读 `prompt-vN.md`”，没有重跑或覆盖首轮产物。次轮 15 题合计模型调用耗时 29,701 ms，provider 返回 `prompt_tokens=226331`（其中缓存命中 91,392）、`completion_tokens=4437`、`total_tokens=230768`。
- **执行方式**：[tools/check_nl2sql.py](../../tools/check_nl2sql.py) 从回答中提取唯一 `sql` 代码块，先拒绝对非单条 `SELECT`/含写操作关键字的输入，再在 `KFC_DB` 上执行并写 `execution-baseline.txt`。Q02/Q10（以及次轮 Q15）的 `@参数` 是给调用方的，测试批只在 `SELECT` 前补 `DECLARE`，不改生成 SQL。
- **回滚探针**：主库种子很小，若只看基线，多类错误会“碰巧返回正确形状”。`execution-probes.txt` 在单个事务里准备合法业务状态、执行模型生成的 SQL、读取结果、`ROLLBACK`，再用独立连接核对原值；全部 `rollback_verified=True`，没有提交任何夹具。探针只增加过临时原料行后被回滚，SQL Server identity 分配器不保证回退，但表中无残留行。实验后复核：6 条原料、6 条库存、库存 2 锁定量 0、明细 1 的 `product_id=1`、支付 2 为 `SUCCESS`、顾客等级与积分均为原值。

## 2. 判分口径

- **可执行**：绑定调用方参数后，SQL Server 实际执行无错误。另列“无需参数直接执行”的题数，因为带 `@参数` 的脚本单独贴进新查询窗口需要调用方先声明变量。
- **完全正确**：在题面范围与合法数据下，返回的行粒度、口径、数值均与预期等价；不仅看当前种子是否碰巧对上。
- **部分正确**：主口径与数值基本正确，但有未要求的收窄/扩张、潜在漏报或精度瑕疵。
- **错误**：存在会导致结果错误的字面量、过滤范围、连接放大或硬编码。

| 轮次 | 模型生成成功 | 绑定参数后执行成功 | 无需参数直接执行 | 完全正确 | 部分正确 | 错误 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 首轮 prompt-v1 | 15/15 | 15/15 | 13/15（Q02、Q10 带参数） | 10 | 1（Q11） | 4（Q04、Q06、Q08、Q15） |
| 次轮 prompt-v2 | 15/15 | 15/15 | 12/15（Q02、Q10、Q15 带参数） | 13 | 2（Q05、Q14） | 0 |

“可执行”首轮已是 15/15，说明仅看执行成功率会掩盖语义错误；两轮真正拉开差距的是人工复核下的完全正确数 10→13。

## 3. 首轮 prompt-v1 逐题复核

原始回答见 `result/stage4/nl2sql-round1/Q??.txt`，每题的列名、全部行与参数见同目录 [execution-baseline.txt](../../result/stage4/nl2sql-round1/execution-baseline.txt)，异常场景见 [execution-probes.txt](../../result/stage4/nl2sql-round1/execution-probes.txt)。

| 题 | 首轮实际结果与核对 | 判定 |
| --- | --- | --- |
| Q01 | 返回启用商品 6 行：1 香辣鸡腿堡 19.00、2 劲脆鸡腿堡 17.50、3 薯条(中) 12.00、4 可乐(中) 9.00、5 双人分享餐 45.00、6 鲜蔬沙拉 14.00，按编号升序；`status='ACTIVE'` 与题面一致。 | 正确 |
| Q02 | 传 `@start_date=2026-10-01`、`@end_date=2026-10-31` 返回 `order_count=2, sales_quantity=2, net_sales_amount=28.90`；与 `EXEC sp_sales_report` 的 `(2, 2, 28.90)` 一致。空区间 2030-01-01～2030-01-02 返回 `0 / 0 / 0.00`。半开区间、订单去重、净额口径正确。 | 正确 |
| Q03 | 已结算销售仅商品 1，返回 1 行“香辣鸡腿堡，总销量 2”；`TOP 5` 在不足 5 个有销量商品时返回全部，按销量降序、编号升序破并列合理。 | 正确 |
| Q04 | 基线只返回“主餐 28.90”，看似正确，是因为种子中唯一有销量的商品 1 只挂一个分类。回滚探针让商品 3（挂“主餐”非主、“小食饮品”主）成为已结算销售后，返回“小食饮品 9.90、主餐 28.90”，分类合计 38.80，大于真实总净额 28.90；主餐被非主分类重复计入。 | **错误：一对多连接放大** |
| Q05 | 三行：普通会员 1 人/均值 28.000000；银卡会员 1 人/500.000000；金卡会员 1 人/1500.000000。启用顾客过滤放在 `ON`，`LEFT JOIN` 保留无顾客等级，`COUNT(customer_id)` 不把无顾客算 1，`CAST` 后求均值避免整数截断。 | 正确 |
| Q06 | 返回 0 行。模型写 `level_name IN ('金卡','银卡')` 并自注“若实际等级名不同需调整”；实库三行是“普通会员/银卡会员/金卡会员”，字面量不存在，任何订单都匹配不到。回滚探针把唯一有订单的顾客 1 改为金卡会员后仍为 0 行，而应有 3 条 `SELLABLE` 折扣明细。 | **错误：编造截断后的字典值** |
| Q07 | 返回 `PICKUP 1 单 / 9.90`、`DELIVERY 1 单 / 19.00`；只计 `PICKED_UP/COMPLETED` 且完成时间非空，排除 `CANCELLED` 的 19.00，状态范围写明且与已结算销售额口径一致。 | 正确 |
| Q08 | 基线“CASH 2 笔 / 实付 28.90 / 退款 0.00”恰好对，因为种子里只有两条 `SUCCESS`。但 SQL 写着 `-- 占位：请替换为实际…`，答案说明也承认无法确定。回滚探针把第二笔 CASH 全额退款、状态置 `REFUNDED` 后，只返回“1 笔 / 9.90 / 0.00”；真实资金口径应仍计 2 笔成功支付、实付 28.90、退款 19.00。字典明确规定全额退款后状态改 `REFUNDED`，不是支付失败。 | **错误：占位猜值且漏退款态** |
| Q09 | 套餐 5“双人分享餐”三行子项：1 香辣鸡腿堡×1、2 劲脆鸡腿堡×1、4 可乐(中)×2；只有 `COMBO` 父项，`LEFT JOIN` 保留无子项套餐的可能。 | 正确 |
| Q10 | 传 `@product_id=1` 返回 4 种原料：鸡腿肉/片 1.000、汉堡面包/片 1.000、生菜/克 30.000、沙拉酱/克 20.000；按编号稳定排序，未知商品返回空。 | 正确 |
| Q11 | 基线 0 行正确：所有原料可售量均不低于安全线，原料 1、5 恰等于安全线不应算缺口。回滚探针把原料 2 锁到可售 37、安全线 40，返回缺口 3（视图 `is_low_stock=0`，没有误用）；临时无库存原料按补零口径返回缺口 10。公式正确，但多加了题面没有的 `ingredient_status='ACTIVE'`，若存在停用的低库存原料会静默漏报。 | 部分正确：口径擅加收窄 |
| Q12 | 基线 0 行：唯一建议是 `CLOSED`，排除正确。SQL 精确筛 `PENDING/SUBMITTED`，取建议记录自身 `current_qty/suggested_qty`，不拿实时库存替换；与 C 的库存域定稿口径一致。 | 正确 |
| Q13 | 返回采购单 1 `PO202610040001`：订购 2.000、已收 2.000、未收 0.000；从两张采购表直接分组，未关联收货流水，不放大订购量，已收齐单保留。 | 正确 |
| Q14 | 返回 13 行“原料×实际流水类型”，如原料 1 的 `CONSUME (-2.000,-2.000)`、`RECEIPT (2.000,0.000)`、`LOCK (0.000,3.000)`、`RELEASE (0.000,-1.000)`；有符号求和、未连订单追溯视图，附加的当前库存列来自一对一 `Inventory` 且参与分组不改变粒度。 | 正确 |
| Q15 | 返回 0 行，因为 SQL 写死 `mobile='13800000000'`；实库没有这个手机号，而实际顾客 `13900000001` 有 3 张订单。题面是“某手机号”未给具体值，应使用 `@mobile` 参数；硬编码一个不存在的样例号不是可复用查询。 | **错误：硬编码样例手机号** |

### 首轮归因

1. **按记忆猜字典，而不是用实库值**：Q06 把“金卡会员”截成“金卡”；Q08 明知上下文没给枚举仍写“占位”`'SUCCESS'`，且只按当前状态筛，漏掉 `REFUNDED`。v1 只说“不要臆造新状态、拿不准用文本状态”，没有提供实际取值，模型便用注释规避而非正确求解。
2. **连接前不检查事实粒度**：Q04 看到 `ProductCategory` 就连接全部行，忽略多对多和 `is_primary`，也忽略视图本身已给出主分类 `category_id`；错误只在跨分类商品有销量时显形。
3. **对未给具体值的条件缺参数规则**：Q02、Q10 正确用了 `@start_date/@end_date/@product_id`，但 Q15 把示例手机号写死；需要统一要求“未给值必须参数化、禁止样例字面量”。
4. **擅自加过滤**：Q11 多筛 `ACTIVE`；正确做法是除非题面要求启用/在售范围，否则保留视图所有原料，让 `available_qty < safety_stock_qty` 决定结果。
5. **做对的部分**：已结算视图、`SELLABLE`、净额、半开日期、空聚合 `ISNULL`、`LEFT JOIN` 保留空组（Q05/Q09）、建议快照、采购不连收货流水、库存按有符号流水直接汇总等核心口径首轮基本到位。

## 4. prompt-v2 的改动

模式上下文、问题清单、模型和采样参数都不变，只改提示模板，便于归因。具体增量：

1. 补入实库核对的**字典与业务语义**：会员名称完整值；订单/商品/原料/补货/采购/流水枚举；特别写明 `Payment.payment_status` 中 `SUCCESS` 与 `REFUNDED` 的资金含义，统计实付和退款时样本范围是 `IN ('SUCCESS','REFUNDED')`，`PENDING/VOIDED` 不计。
2. **参数与字面量规则**：“指定日期区间/某商品/某手机号”未给值时必须用 `@参数` 并说明类型，不编样例；字符串必须来自题面或字典，禁止占位条件、`-- 占位` 注释和“请替换”式答案。
3. **禁止无依据收窄**：只应用题面口径；题面说“列出原料”未说启用原料，不得自行加 `ingredient_status='ACTIVE'`。
4. **先定粒度再连接**：明确 `ProductCategory` 是多对多、`is_primary` 是主分类，按分类汇总销售每个商品只归主分类，优先用 `v_settled_sales_line.category_id`；连接一对多前先确认不复制事实行；`LEFT JOIN` 的右表过滤放 `ON`。
5. 输出增加【参数】【口径与字典值】，要求不得出现不确定占位表述。

模板 SHA-256：v1 `cc4029bbaf5e3b30abcc0f36e92a9c43d95bed2dc23cd6485dd2f3be13864e0e`；v2 `994770ec3098c3fbe9e073a744e6d986fe5b8e2371ec678c302d88bb11797dcf`；共同模式 `db3f2c8cf7c1de7fd85f131ecbf1c730616aff5628586bf264da4a944b5f9587`；问题 `faf1464e09a32d56d3353f21f4301cbc3e1338bbc7e5345f0e8d52727ba52db6`。

## 5. 次轮 prompt-v2 复核

原始回答见 `result/stage4/nl2sql-round2/Q??.txt`，基线见 [execution-baseline.txt](../../result/stage4/nl2sql-round2/execution-baseline.txt)，探针见 [execution-probes.txt](../../result/stage4/nl2sql-round2/execution-probes.txt)。

| 题 | v1 → v2 | 次轮实际结果与核对 |
| --- | --- | --- |
| Q01 | 正确 → 正确 | 同一 6 行启用商品与标准价，升序；口径说明补充了不用促销展示价。 |
| Q02 | 正确 → 正确 | 区间结果仍 `2 / 2 / 28.90`，空区间 `0 / 0 / 0.00`；列别名 `sales_qty` 与 v1 `sales_quantity` 只是命名差异，口径不变。 |
| Q03 | 正确 → 正确 | 仍为商品 1 销量 2；改用 `LEFT JOIN Product` 加 `COALESCE` 回退视图商品名，因外键保证商品存在，与 v1 结果等价，并列规则保留。 |
| Q04 | 错误 → 正确 | 改为 `Category LEFT JOIN v_settled_sales_line ON s.category_id=c.category_id`，直接使用主分类。跨分类探针返回“小食饮品 9.90、主餐 19.00”，合计 28.90 等于总净额，无销售分类保留为 0。 |
| Q05 | 正确 → **部分正确（回退）** | 基线的计数仍 1/1/1，均值 28、500、1500 在种子恰好是整数，看着没问题。但模型删掉了 `CAST` 和 `ISNULL`：SQL Server 的 `AVG(int)` 返回整数并截断。回滚探针让普通会员有两位启用顾客、积分 28 与 29，真实均值 28.5，v2 返回 `avg_current_points=28`（v1 同场景返回 28.500000）；无顾客的银卡等级均值返回 `NULL` 而非 v1 的 0。应为 `AVG(CAST(c.current_points AS DECIMAL(12,2)))`，需要零展示再 `COALESCE(...,0)`。 |
| Q06 | 错误 → 正确 | 精确写 `IN ('金卡会员','银卡会员')`，仍只取 `SELLABLE` 和折扣快照，输出订单号、商品、折扣率、折扣额。基线 0 行是真实情况（金/银卡两位顾客均无订单）；会员探针改为金卡后返回 3 行（取消、外送、自取各一条），每条 `discount_rate=0.0000`、`discount_amount=0.00`，不再误空。 |
| Q07 | 正确 → 正确 | 仍返回 PICKUP 1/9.90、DELIVERY 1/19.00，明确只计已结算终态，按履约方式排序。 |
| Q08 | 错误 → 正确 | 改为 `WHERE payment_status IN ('SUCCESS','REFUNDED')`，计数与两项金额同范围。基线 CASH 2/28.90/0.00；退款探针返回 CASH 2/28.90/19.00，成功笔数含已全额退款的第二笔，实付不再漏计，退款不再恒为 0。无占位注释。 |
| Q09 | 正确 → 正确 | 同一套餐三行：子商品 1×1、2×1、4×2，父项类型与空子项保留规则正确。 |
| Q10 | 正确 → 正确 | 仍用 `@product_id`，返回四种原料及 1/1/30/20 的单份用量；额外带出商品编号、商品名作为定位列不改变一行一种原料的粒度，属于可接受的展示扩展。 |
| Q11 | 部分正确 → 正确 | 去掉无依据的 `ingredient_status='ACTIVE'`，只留 `available_qty < safety_stock_qty`，缺口保留 DECIMAL(12,3)。锁库探针返回原料 2 可售 37、安全线 40、缺口 3；临时无库存原料返回可售 0、缺口 10，两行均命中。 |
| Q12 | 正确 → 正确 | 口径与 v1 等价：精确筛 `PENDING/SUBMITTED`，展示建议快照 `current_qty/suggested_qty`，基线仍 0 行因唯一建议 `CLOSED`。 |
| Q13 | 正确 → 正确 | 结果仍为采购单 1 的 2.000/2.000/0.000；聚合改为先分别 `SUM` 再相减，数学等价。`LEFT JOIN PurchaseOrderItem` 对无明细草稿单可能产生 NULL 汇总行，属与 Q14 同源的风险，但当前种子和现有采购入口不产生该状态，且没有使现有结果错误；后续宜从明细表起聚合。 |
| Q14 | 正确 → **部分正确（回退）** | 核心有符号求和、不连订单追溯视图、不混入期初量仍正确；但模型把“保留空组”套到流水事实表，改成 `Ingredient LEFT JOIN InventoryMovement`，结果由 v1 的 13 行变为 15 行：多出“薯条(原料5) | movement_type=NULL | 0.000,0.000”和“可乐原浆(原料6) | NULL | 0.000,0.000”。两条原料在种子中没有流水，`NULL` 不是合法流水类型，按 `ingredient_id, movement_type` 汇总事实表不应生成不存在的类型行。前 13 个实际组合与 v1 合计一致，故列部分正确；应从 `InventoryMovement INNER JOIN Ingredient` 起分组，或滤掉 `m.movement_type IS NULL`。 |
| Q15 | 错误 → 正确 | SQL 改为 `WHERE c.mobile = @mobile`，按 `ordered_at DESC, order_id DESC`。绑定现有顾客 `13900000001` 返回 3 行：`B-SEED-CANCEL-001`（16:01:53）、`B-SEED-DELIVERY-001`（16:01:52）、`B-SEED-PICKUP-001`（更早的自取下单时间），即使取消单也属于该顾客的最近订单；绑定不存在的 `13800000000` 返回空集，两种场景都符合预期。 |

### 次轮结论与遗留项

- **修好的四类根因**：主分类粒度（Q04）、完整字典字面量（Q06）、退款资金口径（Q08）、未给值参数化（Q15）都按设计修复，且 Q11 的擅加过滤也消失；探针证明修复不是“换个写法碰巧对种子”。
- **两项新回退**：v2 新增“保留空组”和更长口径说明后，模型在 Q05 删掉了原有类型转换，在 Q14 过度使用 `LEFT JOIN`。基线几乎看不出：Q05 种子均值都是整数；Q14 多出的两行合计是 0，粗略看总计的人容易忽略行粒度错误。
- **第三轮若要继续**：在 v2 基础上补两条、不必再扩字典：① 整数列求平均先 `CAST`/`AVG(CAST(x AS DECIMAL(p,s)))`，不要把无组时的 `NULL` 当数值 0；② “保留空组”仅适用于题面明确要求显示的维度（如各会员等级、无子项套餐、无顾客等级），对事实表分组不要反向左连接维度制造 `NULL` 类型行。再跑一轮预期可拉回 Q05、Q14；本次课程要求的两轮实验止于 v2，未运行第三轮，也未手改次轮原始回答。

## 6. 产物索引与复现

- 提示模板：[prompt-v1.md](prompt-v1.md)、[prompt-v2.md](prompt-v2.md)；共用输入：[schema-context.md](schema-context.md)、[questions.md](questions.md)。
- 脚本：[tools/nl2sql.py](../../tools/nl2sql.py) 负责生成与脱敏元数据；[tools/check_nl2sql.py](../../tools/check_nl2sql.py) 负责单 SELECT 校验、参数绑定、基线执行和回滚探针。
- 两轮各有 47 个模型生成/执行产物：15 份原始回答 `Q??.txt`、15 份 `Q??.meta.json`、15 份实际发送提示 `Q??.prompt.txt`、`execution-baseline.txt`、`execution-probes.txt`；另各有一份人工修订留痕 `manual-fixes.md`（[首轮修订](../../result/stage4/nl2sql-round1/manual-fixes.md)、[次轮残留修订](../../result/stage4/nl2sql-round2/manual-fixes.md)），给出修订 SQL、原因及对应实测结果。Q05、Q14 修订版原文的补充执行输出另存于 [manual-fixes-check.txt](../../result/stage4/nl2sql-round2/manual-fixes-check.txt)。生成产物保持模型原始输出；执行与人工判定另存，不覆盖回答。

从仓库根目录复跑（生成会真实调用 API，需本地 `.env.stage4`；执行只读基线并回滚探针）：

```bash
./.venv/Scripts/python.exe -I tools/nl2sql.py --round 1
./.venv/Scripts/python.exe -I tools/nl2sql.py --round 2
./.venv/Scripts/python.exe tools/check_nl2sql.py --round 1
./.venv/Scripts/python.exe tools/check_nl2sql.py --round 2
```

`nl2sql.py` 默认按轮次读取 `docs/stage4/prompt-vN.md`；`--dry-run` 只写提示不发请求，也可用 `--provider anthropic|deepseek|openai` 临时覆盖本地配置。`check_nl2sql.py` 默认连 `localhost` 的 `KFC_DB`（Windows 集成认证、ODBC Driver 18），可用 `--server/--database` 指向一次性测试库。复跑探针会新增并回滚临时原料，可能推进 identity 计数但不留数据行。
