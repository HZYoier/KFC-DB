# 第三阶段个人实验报告（成员 B，初稿）

**姓名：张奕希　学号：24325328**

## 1. 实验任务

本阶段我继续负责订单、支付和履约部分。在第二阶段已有流程的基础上，增加会员折扣快照、销售统计、订单完成检查、累计销售查询和套餐递归查询，再用提交、回滚及并发实验检查订单和库存是否一致。

我的实现主要在 `21b` 至 `26b`，回归入口为 `28b`。折扣函数由 A 提供，库存和收货过程由 C 提供。我负责调用这些接口，并核对订单金额、状态和库存变化能否对应起来。

## 2. 实验思路与环境

我先沿着收银到取餐的流程看了一遍数据。套餐父项负责计价，子项告诉配餐员每种商品要做几份。库存则分两步处理，下单时预留，制作完成时实扣。到了取餐或送达，订单已经扣过库存，接下来处理的是交付状态和积分。后面的查询和测试都是顺着这两条线做的。

测试环境为 Windows、本机 SQL Server 2025、ODBC Driver 18、Python 和 Flask。数据库实例为 `localhost\MSSQLSERVER2`。每次联调创建独立测试库，使用真实建表、种子、v1.0 迁移和正式 v1.1 迁移，结束后清理。SQLCMD 的脚本包含由测试入口展开后逐批执行。

## 3. 实验步骤、核心代码与运行结果

### 3.1 保存会员折扣并解决分币尾差

1. **做了什么。** 我把员工下单和顾客下单两条路径都接到 A 的 `fn_calculate_discount`，先算整单优惠，再按每行毛额的比例分到售卖明细上。分摊好的金额连同折扣率写回明细，订单头保存折后总额。
2. **解决了什么问题。** 每行四舍五入以后加起来，有时会和整单优惠差几分钱。另外，会员等级以后还会变，拿现在的折扣反推旧单，可能就对不上原来收的钱。我在下单时把这两个问题一起处理。
3. **实现了什么功能。** 两条下单路径能用同一套规则得到相同结果。后面查单可以直接看到当时的优惠，套餐组件只参与配餐和库存计算，整单优惠分到实际收费的商品行上。

取整单折扣和初步分摊的核心代码如下，以下节选省略中间的参数检查。

```sql
SELECT @rate = discount_rate, @discount = discount_amount
FROM dbo.fn_calculate_discount(@customer_id, @gross, NULL);

DECLARE @split TABLE (
    item_id BIGINT PRIMARY KEY,
    gross DECIMAL(10,2),
    share DECIMAL(10,2)
);
INSERT @split
SELECT order_item_id, line.gross,
       ROUND(@discount * line.gross / @gross, 2)
FROM dbo.SalesOrderItem
CROSS APPLY (VALUES (
    CONVERT(DECIMAL(10,2), ROUND(unit_price * quantity, 2))
)) line(gross)
WHERE order_id = @order_id AND item_role = 'SELLABLE';

DECLARE @residual DECIMAL(10,2) =
    @discount - (SELECT SUM(share) FROM @split);
```

`@residual` 就是分摊后的尾差。实际实现先按行毛额从大到小处理，同额按明细 ID 排序。正尾差只能补到该行毛额，负尾差只能减到零。一行容量不够，就继续分给下一行。计算前面各行已经能容纳多少尾差，用的是这个窗口表达式。

```sql
SUM(available) OVER (
    ORDER BY gross DESC, item_id
    ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING
)
```

按上述顺序找到每行可分配的部分后，实际修正用下面的表达式。正、负尾差共用同一段计算，`SIGN` 决定加还是减。

```sql
UPDATE s SET share = share + SIGN(@residual) *
    CASE WHEN ABS(@residual) <= r.before_line THEN 0
         WHEN ABS(@residual) - r.before_line >= r.available
              THEN r.available
         ELSE ABS(@residual) - r.before_line END
FROM @split s JOIN ranked r ON r.item_id = s.item_id;
```

我用一个金额很小的例子检查了尾差怎么分。测试中把五件商品的单价都设为 0.10 元，整单优惠 0.03 元，最后应恰好三行各优惠 0.01 元。测试逐行核对了分摊结果，再核对下面两个等式。

```text
整单折扣额 = 所有 SELLABLE 明细的 discount_amount 之和
订单总额 = 所有 SELLABLE 明细的毛额之和 − 整单折扣额
```

分摊完成后，再写回快照和订单总额，并在同一事务调用 C 的锁库过程。库存不足时，下单和折扣快照一起回滚。

```sql
UPDATE i SET discount_rate = @rate, discount_amount = s.share
FROM dbo.SalesOrderItem i JOIN @split s ON s.item_id = i.order_item_id;
SET @total = @gross - @discount;
UPDATE dbo.SalesOrder
SET total_amount = CONVERT(DECIMAL(10,2), @total),
    updated_at = SYSDATETIME()
WHERE order_id = @order_id;
EXEC dbo.sp_lock_order_inventory @order_id = @order_id;
```

### 3.2 把折扣快照显示到收银支付详情

1. **做了什么。** 我从 `sp_get_order_for_payment` 的第二份结果取出折扣率和折扣额，把两列加到收银工作台的售卖明细里，再用实际查询返回的数据核对显示。
2. **解决了什么问题。** 原来的页面只列单价和应收总额，遇到有折扣的单子时，很难看出总额是怎么来的。加上行折扣后，收银员可以顺着明细核一遍，再看下面的实付金额。
3. **实现了什么功能。** 支付详情能逐行展示优惠，实付输入框默认带出数据库保存的订单总额。连到旧版库时，页面照原有字段显示；升级前的订单没有折扣快照时，折扣率显示为横线。

SQL 查询只选择实际售卖项。

```sql
SELECT i.order_item_id, i.product_id, p.product_name,
       i.quantity, i.unit_price, i.promotion_id,
       i.discount_rate, i.discount_amount
FROM @head h
JOIN dbo.SalesOrderItem i ON i.order_id = h.order_id
JOIN dbo.Product p ON p.product_id = i.product_id
WHERE i.item_role = 'SELLABLE'
ORDER BY i.order_item_id;
```

模板把 `0.9300` 格式化为 `93.00%`，折扣额直接显示数据库返回的值。

```jinja2
{% elif key == 'discount_rate' %}
  {{ '{:.2%}'.format(value) if value else '—' }}
{% elif key in ('total_amount','paid_amount','refunded_amount',
                'unit_price','discount_amount') %}
  <span class="amount">¥{{ value }}</span>
```

![图1 收银支付详情](../../../result/stage3/b-report-draft-2026-12-02/cashier-live.png)

图1 是收银员登录后，通过支付详情请求打开的订单。商品数量、成交单价和会员折扣额在同一张表里，下面直接带出这笔订单的实付金额。

![图2 顾客查单页面](../../../result/stage3/b-report-draft-2026-12-02/customer-live.png)

图2 是用同一轮测试中顾客下单所得的取餐码查回的订单。页面返回订单状态、金额和商品信息。

### 3.3 统一销售口径并编写统计过程

1. **做了什么。** 我建了一个已结算销售明细视图，让订单统计过程和 A 的商品汇总函数从同一份明细取数。过程先查区间总计，再按商品分组返回第二份结果。
2. **解决了什么问题。** 如果按下单日期直接汇总，跨天完成的订单会记到前一天，取消单也可能混进去。套餐父项和组件同在一张明细表里，直接数明细还会把配餐用的组件算成销售。
3. **实现了什么功能。** 可以按完成日期查询订单数、销售数量和净额，也可以接着查看每种商品的销售情况。空区间仍有一行零值汇总，界面能直接显示查询结果。

视图的关键条件和金额表达式如下。

```sql
CONVERT(DECIMAL(12,2), a.gross_amount - i.discount_amount)
    AS net_amount
-- 省略表连接
WHERE o.order_status IN ('PICKED_UP','COMPLETED')
  AND o.completed_at IS NOT NULL
  AND i.item_role = 'SELLABLE'
  AND i.quantity > 0;
```

日期筛选采用左闭右开的区间，结束日期的次日零点不属于本次查询。最大日期 `9999-12-31` 单独处理，避免再加一天溢出。

```sql
DECLARE @exclusive DATE = DATEADD(
    DAY, 1, NULLIF(@end_date, CONVERT(DATE, '99991231', 112))
);
-- 两份结果都使用同一条件
WHERE completed_at >= @start_date
  AND (@exclusive IS NULL OR completed_at < @exclusive);
```

测试使用午夜前后两笔完成订单检查日期边界，也比较了 B 过程与 A 函数的同区间结果。空区间返回订单数 0、数量 0、金额 0，商品明细为空。空日期和倒置日期分别返回 54201、54202。

![图3 店长销售报表](../../../result/stage3/b-report-draft-2026-12-02/sales-live.png)

图3 是店长进入报表、选择日期后看到的页面。上方三项汇总和下面的商品明细分别对应过程返回的两份结果，我用 SQL 查出的数量与金额逐项核过。

### 3.4 增加订单完成触发器和累计销售查询

1. **做了什么。** 我用 `inserted` 和 `deleted` 先取出本次进入终态的全部订单，再用这组编号检查明细、金额和库存流水。累计查询则先按日期算当天净额，再用窗口函数相加。
2. **解决了什么问题。** 实验里我专门把两笔订单放进同一个 UPDATE，其中一笔金额差一分钱。触发器如果只拿一条记录检查，另一笔就可能漏过去。累计金额也要先明确每行代表一天，再指定累加顺序。
3. **实现了什么功能。** 两笔数据都正确时可以一起更新，其中一笔有问题时，整条 UPDATE 回滚。累计查询每个有销售的日期返回一行，最后一行能和同期销售净额总和对上。

我另外试了一次只把已取餐订单的 completed_at 改成 NULL。原先触发器看见语句没改 order_status 就退出了，结算视图里的明细从两行少到一行。现在由表上的 CK_SalesOrder_CompletedAt 检查两个终态的完成时间，单独清空、整批更新里夹一条空时间都会返回 SQL Server 547。给了时间但上一步状态不对，仍由触发器报 54211。重新查两张订单，时间、销量和净额都与修改前一致。见[补充回归记录](../../../result/stage3/b-completion-integrity.txt)。

终态订单集合的提取是触发器的核心。

```sql
DECLARE @finished TABLE (order_id BIGINT PRIMARY KEY);
INSERT @finished
SELECT i.order_id
FROM inserted i JOIN deleted d ON i.order_id = d.order_id
WHERE d.order_status NOT IN ('PICKED_UP','COMPLETED')
  AND i.order_status IN ('PICKED_UP','COMPLETED');
```

后面的检查都用 `@finished` 一次处理本次受影响的订单。比如订单总额必须等于售卖明细净额之和，否则返回 54213；缺实扣流水返回 54214。正常两行一起完成可以通过，其中一行金额差 0.01 元时，整批被拒绝。

累计查询先按日期聚合，再指定 `ROWS UNBOUNDED PRECEDING`。

```sql
WITH daily AS (
    SELECT CONVERT(DATE, completed_at) AS sale_date,
           SUM(net_amount) AS sales_amount
    FROM dbo.v_settled_sales_line
    GROUP BY CONVERT(DATE, completed_at)
)
SELECT sale_date, sales_amount,
       SUM(sales_amount) OVER (
           ORDER BY sale_date ROWS UNBOUNDED PRECEDING
       ) AS cumulative_sales_amount
FROM daily
ORDER BY sale_date;
```

这里一行代表一个实际有销售的日期。测试核对日期不重复、每行累计值正确，以及最后累计额与视图总净额相等。

### 3.5 按订单快照递归展开套餐

1. **做了什么。** 我从订单明细中找出没有父项的售卖行，再根据 `parent_order_item_id` 逐层找出同一张订单里的子项。每递归一次，就把当前明细编号加到路径里。
2. **解决了什么问题。** 配方以后可能调整，配餐需要的是下单时这笔订单实际包含的商品。我查订单快照时还遇到一个容易算重的地方，子项的数量在下单时已经乘过套餐份数。
3. **实现了什么功能。** 可以展开整张订单，也可以选中一个中间明细只看它下面的内容。结果同时给出整单需要几份、每份父项含几个子项，以及各行的金额，查不到编号时返回空结果。

递归连接和防环条件如下。锚点和递归段的路径都转换为 `VARCHAR(256)`，保证类型和长度一致。

```sql
FROM item_tree AS t
JOIN dbo.SalesOrderItem AS i
  ON i.order_id = t.order_id
 AND i.parent_order_item_id = t.order_item_id
WHERE i.item_role = 'COMPONENT'
  AND CHARINDEX(
      '/' + CONVERT(VARCHAR(20), i.order_item_id) + '/',
      t.item_path
  ) = 0
```

整单展开数量直接返回 `t.quantity`，每份父项包含多少个子项才用子项数量除以父项数量。路径中的斜杠让编号 1 和 11 能被区分，最后再用 `OPTION (MAXRECURSION 10)` 限制递归深度。

![图4 套餐递归结果](../../../result/stage3/b-report-draft-2026-12-02/03-recursion.png)

图4 先查真实的一层套餐，再在回滚事务中构造两层。分别查询根、中间节点、叶子和不存在的编号。两层明细是我为验证递归临时加的，查完之后回滚了这组数据。

### 3.6 验证制作完成事务的提交和回滚

1. **做了什么。** 我先让测试订单经过付款和开始制作，再打开一个外层事务调用 `sp_finish_production`。正常轮提交后重新查询，回滚轮等过程写完后主动抛错，再逐项查恢复结果。
2. **解决了什么问题。** 制作完成时会同时更新状态、时间、库存和流水，外送还多一条配送记录。比如配送写入后出错，如果库存已经扣了但只把订单状态改回来，下一次重新制作就会对不上库存。
3. **实现了什么功能。** 自取和外送能各自进入对应的待取或待配送状态。测试也能确认，缺明细、无预留、预留不足及重复制作都会被拒绝，写入过程中出错则能恢复整笔记录。

业务过程保留调用方事务所有权。独立调用时自己开事务，处在外层事务中时只建立保存点。

```sql
DECLARE @entry_trancount INT = @@TRANCOUNT;
-- 实际过程还声明了操作员工变量
IF @entry_trancount = 0 BEGIN TRANSACTION;
ELSE SAVE TRANSACTION B_finish_production;

-- 校验岗位、订单状态和售卖明细后
EXEC dbo.sp_consume_order_inventory @order_id = @order_id;

IF @entry_trancount = 0 COMMIT TRANSACTION;
```

异常时，自己开启的事务可以完整回滚；外层事务仍可提交时退到保存点；`XACT_STATE()=-1` 时只能由调用方完整回滚。

```sql
IF @entry_trancount = 0 AND XACT_STATE() <> 0
    ROLLBACK TRANSACTION;
ELSE IF @entry_trancount > 0 AND XACT_STATE() = 1
    ROLLBACK TRANSACTION B_finish_production;
THROW;
```

![图5 厨师制作队列](../../../result/stage3/b-report-draft-2026-12-02/chef-live.png)

图5 是收银完成付款后，厨师登录看到的制作队列。我在这里确认订单已经进入后厨流程。

![图6 配餐明细](../../../result/stage3/b-report-draft-2026-12-02/packer-live.png)

图6 展示了配餐员拿到的订单和商品明细。看完对应商品与份数后，配餐员可以执行制作完成。

![图7 提交与重复制作完成](../../../result/stage3/b-report-draft-2026-12-02/04-commit.png)

图7 对照自取和外送的提交结果。制作完成后再次调用返回 52401，终态也不能重新制作。后续真正取餐和送达时，测试再次核对库存没有变化。

回滚测试故意在过程已经成功写入后抛出 54222，随后比较事务前后的完整行快照。检查对象包括库存、库存流水、库存数量审计、补货建议，以及本单订单、明细、配送、积分流水和顾客积分等级。

![图8 写入后的强制回滚](../../../result/stage3/b-report-draft-2026-12-02/05-rollback.png)

图8 先出现待配送和制作完成时间，抛错后恢复为制作中，完成时间为空，配送记录和实扣流水均恢复为零，事务数为零。不存在订单、无明细、无预留量和锁定量不足也都做了拒绝测试。

![图9 待取餐叫号](../../../result/stage3/b-report-draft-2026-12-02/waiter-live.png)

图9 是制作完成后叫号员看到的待取餐订单，可以按订单号与取餐码核对。

![图10 骑手配送工作台](../../../result/stage3/b-report-draft-2026-12-02/rider-live.png)

图10 记录了骑手验证流程中的配送工作台。订单认领和确认送达的状态也在联调脚本中回查了数据库。

### 3.7 验证订单与补货并发及两笔竞争购买

1. **做了什么。** 我开了订单、补货和观察三个 SQL 连接。前两个分别跑制作完成和收货，观察连接查 DMV，确认哪个会话在等，再决定提交还是回滚。两笔同时购买时，各线程用自己的连接等到一起启动。
2. **解决了什么问题。** 刚开始如果只看最后库存，会分不清两个请求是按顺序跑完，还是有一个真的等过锁。竞争购买还要查失败方有没有留下订单或流水，单看页面报库存不足并不能确认这一点。
3. **实现了什么功能。** 实验能比较订单提交和回滚后补货得到的两个库存值，也能确认两笔各买 6 件时只成功一笔。每种情况我都跑了三轮，最后还查了订单状态、锁定量和库存流水。

协调时先等待 DMV 出现目标会话的阻塞信息，再决定提交或回滚持锁事务。

```sql
SELECT session_id, blocking_session_id, wait_type, wait_resource
FROM sys.dm_exec_requests
WHERE session_id = ? AND blocking_session_id = ?;
```

两笔购买用 `Barrier(2)` 同时放行。每一笔购买从创建订单到制作完成处在同一外层事务内，成功提交，出错回滚。库存预留仍调用 C 的锁库过程，其事务内库存校验决定哪笔可以成功。

```python
barrier = Barrier(2)
# 每个线程使用自己的 SQL 连接
barrier.wait(timeout=10)
step(c, 'buy', OrderNo=number)
```

![图11 订单补货与并发购买](../../../result/stage3/b-report-draft-2026-12-02/06-concurrency.png)

图11 的三组结果分别为 P=13、15、4。前两组从 P=10 开始，订单扣 2、补货加 5。回滚轮锁定量恢复为 2，订单仍在制作中。竞争购买时每单购买 6，只有一单成功，失败单没有留下订单头，P 最终为 4、锁定量为 0。

## 4. 实验体会

刚开始做折扣时，我以为把整单优惠按比例分给每个商品，再保留两位小数就可以了。后来用五件一角钱的商品试了一遍，发现每行如果都按同样的方式取整，最后未必能凑出三分钱。这时候只看页面总额很难找出是哪一行有问题。我先把每行毛额、分摊结果和尾差单独列出来，再沿着代码看每一分钱是怎么分出去的。做完以后，看到支付详情里的折扣额，我就能拿它和订单总额对着查了。

套餐递归也是读数据时才把问题想清楚的。我下了两份套餐，查到可乐数量是四份，才意识到组件行存的是整单数量。如果查询里再乘一次父项数量，就成了八份。后来我先用一层的真实订单对照数量，再临时加一层明细，分别从根和中间节点查询。这样能把父子关系和份数计算拆开检查。

事务部分，我印象最深的是在制作已经完成以后再抛错。之前只检查过坏参数会报错，这一步在写入前就停了，看不出回滚做了什么。外送这次先生成制作完成时间和配送记录，再触发回滚。我回头查订单、库存和流水，逐项确认它们都回到之前的状态。重复调用测试也让我确认了实扣发生在哪一步，之后验收取餐和送达时就知道该查哪几张表。

做并发实验时，两个连接的先后顺序会直接影响结果。先在观察连接看到补货正在等，再放行订单事务，才有办法解释为什么一次补货后是 13，另一次是 15。回滚那轮还恢复了 2 件锁定量，所以我在看结果时把现有量和可售量分开了。到了 P×6 的实验，我也会顺手查失败单的编号和库存流水，看它有没有留下半张订单。这几次跑完，我对事务里的每一步究竟读了什么、写了什么，比只看最终状态时清楚多了。

## 5. 代码与证据

图1、2、3、5、6、9、10 来自正式 v1.1 联调时的实际页面响应。图4、7、8、11 对应 SQL 运行记录。

- [订单过程、折扣及销售视图](../../../sql/stage3/21b_order_programmability.sql)
- [订单完成触发器](../../../sql/stage3/22b_order_triggers.sql)
- [累计查询](../../../sql/stage3/23b_window_queries.sql)
- [套餐递归查询](../../../sql/stage3/24b_recursive_query.sql)
- [制作完成事务实验](../../../sql/stage3/25b_tx_order_completion.sql)
- [订单并发步骤](../../../sql/stage3/26b_order_concurrency.sql)
- [B 域回归](../../../sql/stage3/28b_stage3_regression.sql)
- [本次完整复跑输出](../../../result/stage3/b-report-draft-run-2026-12-02.txt)
- [实际页面验证时的联调输出](../../../result/stage3/b-report-ui-run-2026-12-02.txt)
- [12 月 1 日全项目联调及应用测试](../../../result/stage3/b-project-integration-2026-12-01.txt)

复跑命令如下，会创建并清理隔离测试库。

```powershell
.venv/Scripts/python.exe -X utf8 tests/stage3/b_programmability/project_integration.py --sql-server 'localhost\MSSQLSERVER2'
```
