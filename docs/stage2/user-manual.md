# 门店运营系统操作手册（第二阶段 v1.0）

> 日期：2026-11-03（2026-11-09 补订单工作台与顾客自助，§3、§6、§7、§9 按实际界面重写）；属主：A；适用版本：`SchemaVersion = v1.0` 的 `KFC_DB`。
> 口径：**只写已经能点到的界面**。A/B/C 三个域的页面均已交付，2026-11-09 真实迁移与回归通过；此后只增不删，不重排已写章节的编号。

## 1. 运行环境与启动

### 1.1 前置

| 项 | 要求 |
| --- | --- |
| 操作系统 | Windows（本组三台机器均为 Windows） |
| 数据库 | SQL Server，已部署 `KFC_DB`；`v0.1` 用 `sql/stage1/run_all.sql`，迁 `v1.0` 用 §1.4 的顺序 |
| 驱动 | **ODBC Driver 18 for SQL Server**，三台机器同一版本，连接串里显式写驱动名 |
| Python | 3.11 及以上（本机实测 3.13.12）；依赖用 `pip install -r requirements.txt`（Flask 3.1.3、pyodbc 5.3.0，精确版本） |

### 1.2 配置

复制 `config.example.env` 为 `.env`（**`.env` 不进仓库**），按本机改：

| 键 | 说明 |
| --- | --- |
| `KFC_DB_SERVER` | 实例名：`localhost` / `localhost\MSSQLSERVER2` / `.\SQLEXPRESS` |
| `KFC_DB_NAME` | 库名，默认 `KFC_DB` |
| `KFC_DB_DRIVER` | 驱动名，必须是 Driver 18 |
| `KFC_DB_ENCRYPT` / `KFC_DB_TRUST_CERT` | Driver 18 默认强制加密；本机自签证书要 `TRUST_CERT=yes`，演示环境改用可信证书并置 `no` |
| `KFC_DB_QUERY_TIMEOUT` | 查询超时秒数，默认 30 |
| `KFC_SECRET_KEY` | 会话签名密钥。不填则每次启动现生成一把，**重启后要重新登录**；演示环境请填固定值 |
| `KFC_DB_TRUSTED_CONNECTION` | 仅本机冒烟用 Windows 信任连接。**演示环境必须 `no`**：此时 `USER_NAME()` 是 `dbo`，映射不到 `EmployeeAccount`，所有员工过程都会按「操作人未映射」拒绝 |
| `KFC_CUST_DB_LOGIN` / `KFC_CUST_DB_PASSWORD` | 顾客自助页专用：映射到 `cust_app` 的 SQL 登录与口令。两项缺一，注册、读取菜单、下单和查单会提示「系统暂时无法完成操作」 |

### 1.3 启动

```bat
python run.py
```

默认 `http://127.0.0.1:5000`；可用 `KFC_APP_HOST` / `KFC_APP_PORT` / `KFC_APP_DEBUG`（`1`/`true`/`yes` 开调试与自动重载）覆盖。启动只建应用，不建库、不改库。

### 1.4 数据库状态与迁移顺序

| 状态 | 判定 | 说明 |
| --- | --- | --- |
| v0.1 | `SchemaVersion` 无 `v1.0` 行 | 第一阶段对象，迁移前 |
| v1.0 | `SchemaVersion` 有 `v1.0` 行 | 迁移完成，页面按本手册操作 |

迁移三步（仓库根目录，`-b` 遇错退出）。**采集前必须先停应用**，采集期间不要再写库：

```bat
sqlcmd -S localhost -E -C -f 65001 -b -i sql/stage2/capture_baseline.sql ^
       -v SourceBaseline="<v0.1 的提交号>" -v ConfirmAppStopped=YES
sqlcmd -S localhost -E -C -f 65001 -b -I -i sql/stage2/run_migration.sql
sqlcmd -S localhost -E -C -f 65001 -b -I -i sql/stage2/regression.sql
```

第一步少给 `SourceBaseline` 或 `ConfirmAppStopped` 会被入口守卫拒绝——这两个变量不是可选项。

第二步在**一个外层事务**里串 `11a → 11b → 11c → 12`，任何一步失败整体回滚并报错，库仍是 v0.1。第三步必须在第二步**提交后**跑，它按 `SchemaVersion('v1.0')` 行取批次号。

### 1.5 账号

每位员工必须**用自己的数据库登录**连接：员工侧过程一律按 `USER_NAME()` 映射 `EmployeeAccount`（要求 `ACTIVE`，多数还要求岗位匹配），共用部署账户会让所有过程落到 `51004`。员工侧库登录由管理员按 `sql/stage2/provision_employee.template.ps1` 建，口令不入仓库。

顾客端从 `KFC_CUST_DB_LOGIN` / `KFC_CUST_DB_PASSWORD` 取专用数据库连接凭据。`cust_app` 只获得五个顾客过程的 `EXECUTE`（建档、下单、查单、商品目录、取消），没有员工角色。

已部署的演示库更新顾客端时，在 SSMS 中选中应用实际连接的数据库，再更新以下两个存储过程。

1. 更新下单过程。v1.0 执行 [11b](../../sql/stage2/11b_order_migration.sql) 中 `CREATE OR ALTER PROCEDURE dbo.sp_customer_place_order` 所在批次。v1.1 执行 [21b](../../sql/stage3/21b_order_programmability.sql) 中 `ALTER PROCEDURE dbo.sp_customer_place_order` 所在批次。两个批次都到各自的 `GO` 为止。
2. 执行 [顾客取消过程](../../sql/stage2/11b_customer_cancel_order.sql)，然后运行 `GRANT EXECUTE ON dbo.sp_customer_cancel_order TO cust_app;`。如果演示账户映射到另一个受限数据库用户，也将同一过程的 `EXECUTE` 授给该用户。

## 2. 登录与退出

- 打开 `/login`，填**数据库登录名**与口令。口令只保存在服务端进程内存的会话表里（**8 小时**过期），不落库、不写日志；退出登录或进程重启即清除。
- 成功后进 `/`：显示姓名、登录名、岗位、业务角色（可多个）与权限码数量（可展开）。
- 会话有效期 **8 小时**；过期或重启（未设 `KFC_SECRET_KEY`）后需重新登录。右上「退出登录」立即失效。
- 登录失败的三种提示：

| 提示 | 含义 |
| --- | --- |
| 账号或口令不正确，或账号已停用 | `EmployeeAccount` 没有 `ACTIVE` 行，或口令错 |
| 数据库暂时不可用，请稍后重试 | 连不上实例、驱动缺失、证书不受信任 |
| 请输入数据库登录名和口令 | 提交时为空 |

## 3. 岗位与入口

七个岗位与顾客在计划 §6.4 的定位与实际入口（2026-11-09 起全部可用）：

| 岗位（角色码 / 岗位码） | 现在能做什么 | 入口 |
| --- | --- | --- |
| 店长（`store_manager` / `STORE_MANAGER`） | 主数据九类实体的维护；库存调整；补货建议审批/驳回；订单核对、取消与退款 | `/master/`、`/inventory/`、`/orders/` |
| 值班经理（`shift_manager` / `SHIFT_MANAGER`） | 库存看板与流水；补货建议新建/改量/提交；收货 | `/inventory/` |
| 收银员（`cashier` / `CASHIER`） | 商品价目、顾客查询与临时建档、创建订单、收款、按订单号查状态 | `/orders/` |
| 厨师（`chef` / `CHEF`） | 制作队列、开始制作 | `/orders/` |
| 配餐员（`packer` / `PACKER`） | 配餐队列、完成制作、确认自取 | `/orders/` |
| 服务员（`waiter` / `WAITER`） | 取餐叫号看板（只读，无动作） | `/orders/` |
| 骑手（`rider` / `RIDER`） | 待认领订单、我的配送、认领、确认送达 | `/orders/` |
| 顾客 | 建档、下单、查单（手机号 + 取餐码），无需登录员工系统 | `/customer` |

`/orders/` 一页按岗位渲染不同区块，同一个地址对不同岗位显示不同队列；`/customer` 与员工登录无关，直接用 `cust_app` 凭据。

页面上的按钮只按角色码隐藏或显示，**真正的判定在数据库**：缺 `GRANT` 会得到 `229`，岗位不符会得到 `51004`，两者都归成「当前账号无权执行该操作」。不要因为按钮出现过就认为一定有权限。

## 4. 店长：主数据维护

入口 `/master/`，九张卡片对应九个实体：

| 入口 | 实体 | 列表列 |
| --- | --- | --- |
| `/master/category` | 分类 | ID、名称、状态 |
| `/master/product` | 商品 | ID、名称、标准价、类型、状态 |
| `/master/ingredient` | 原料 | ID、名称、单位、安全库存、状态 |
| `/master/member-level` | 会员等级 | ID、等级名、积分倍率、门槛分、状态 |
| `/master/customer` | 顾客 | ID、手机号、类型、等级ID、等级、积分、状态 |
| `/master/bom` | 商品配方 | 商品ID、商品、原料ID、原料、用量 |
| `/master/combo` | 套餐组成 | 套餐ID、套餐、子项ID、子项、数量 |
| `/master/promotion` | 促销活动 | ID、名称、类型、开始、结束、状态 |
| `/master/promotion-rule` | 促销规则 | ID、活动、商品、星期、开始、结束、促销价、优先级 |

**筛选**：有状态列的实体可用 `?status=ACTIVE` / `?status=INACTIVE`；配方、套餐组成、促销规则**没有状态列**，带 `?status=` 会被过程拒绝，页面在提示条报「请检查输入内容」。

**动作**（18 个，每个实体页面下方是它自己的表单）：

| 实体 | 动作 | 填什么 | 规则 |
| --- | --- | --- | --- |
| 分类 | 新建 / 启停 | 名称；ID + 状态 | 名称 ≤ 50 字且不可重名 |
| 商品 | 新建 / 改价 / 启停 | 名称、标准价、类型、分类ID；ID + 新价；ID + 状态 | 类型只收 `SINGLE` / `COMBO`；金额 > 0、最多两位小数 |
| 原料 | 新建 / 修改 | 名称、单位、安全库存；ID + 全部字段 + 状态 | 名称与单位 ≤ 50 字；数量最多三位小数 |
| 会员等级 | 新建 / 修改 / 启停 | 等级名、积分倍率、门槛分；ID + 三字段；ID + 状态 | 倍率 > 0、两位小数；**门槛分允许 0**（默认档） |
| 顾客 | 建档 / 调档 | 手机号、类型；ID + 等级ID | 手机号 11 位数字；类型只收 `GUEST` / `WOW` / `PAID`；重复手机号报冲突 |
| 商品配方 | 设配方 | 商品ID + 每行 `原料ID 用量` | 用量最多三位小数；**空文本 = 清空该商品配方** |
| 套餐组成 | 设组成 | 套餐ID + 每行 `子项ID 数量` | 数量是正整数；空文本 = 清空 |
| 促销活动 | 新建 / 启停 | 名称、类型、开始、结束；ID + 状态 | 结束必须晚于开始；时间按 `YYYY-MM-DDTHH:MM` |
| 促销规则 | 新建 / 修改 | 活动ID、商品ID、星期、开始、结束、促销价、优先级；规则ID + 后五项 | 星期 1–7；时间 `HH:MM` 24 小时制；优先级可 0，数字越大越优先 |

**配方与套餐的填写格式**：一行一条，ID 与数量之间用空格、逗号或冒号分隔都可以，空行忽略。例：

```
1 0.25
3,0.500
```

**错误提示条**：输入不合法 400「请检查输入内容」；重名、重复手机号等唯一约束 409「数据与现有记录冲突」；过程里的业务规则 409「操作未完成，原因见提示」；越权 403「当前账号无权执行该操作」。列表页只经过程取数，**没有对任何岗位开放基表 `SELECT`**。

## 5. 库存与补货

入口 `/inventory/`，一页三块：库存看板、库存流水（可按原料 ID 过滤）、补货建议。

| 操作 | 谁能用 | 填什么 | 规则 |
| --- | --- | --- | --- |
| 调整库存 | 店长 | 原料ID、调整量（正负均可）、原因 | 调整量不能为 0，最多三位小数；原因必填、≤ 50 字 |
| 新建补货建议 | 值班经理 | 原料ID、建议数量 | 数量 > 0，最多三位小数 |
| 修改建议数量 | 值班经理 | 建议ID、新数量 | 同上 |
| 提交审批 | 值班经理 | 建议ID | 提交后等店长审批 |
| 审批 / 驳回 | 店长 | 建议ID；驳回还需原因 | 驳回原因必填 |
| 收货 | 值班经理 | 采购单ID、实收数量（可空） | 数量 > 0 |

按钮按角色显示，但授权与状态机都在数据库过程里；状态不对（如审批已提交前的单子）会按过程定义报错，页面照原样显示提示。

## 6. 订单与履约（收银 / 厨师 / 配餐 / 服务员 / 骑手 / 店长）

入口 `/orders/`。**同一地址按登录岗位渲染不同区块**，页面右上角显示岗位名；所有写操作都是带 CSRF 令牌的表单 POST，按钮按岗位显示，真正的判定仍在数据库。

| 岗位 | 页面区块 | 能做的动作 |
| --- | --- | --- |
| 收银员 | 待支付订单、售卖明细、新建订单、临时建档、订单查询 | 登记顾客（`register`）、创建订单（`create`）、收款（`pay`）、按订单号查状态 |
| 厨师 | 制作队列（订单 + 明细 + 数量） | 开始制作（`start`） |
| 配餐员 | 配餐队列与明细 | 完成制作（`finish`）、确认自取（`pickup`） |
| 服务员 | 取餐叫号（订单号 + 取餐码） | 无，供叫号核对 |
| 骑手 | 待认领订单、我的配送 | 认领（`claim`）、确认送达（`confirm`） |
| 店长 | 可核对的订单 | 取消或退款（`cancel`，原因必填）、按订单号查支付与退款状态 |

**收银下单四步**：

1. 先在「临时建档」填 11 位手机号——老顾客直接返回已有档案，重复手机号不报错；也可以在「新建订单」里直接用手机号查顾客（查不到返回空集合，不是报错）。
2. 「新建订单」填手机号、履约方式、商品 ID 与数量（一行一条），提交生成 `B-` 开头的草稿订单号。**重放同一次提交不会重复下单**：草稿号与会话绑定、订单号唯一约束兜底，刷新重试拿到的是同一张单。
3. 在「待支付订单」点订单号进「售卖明细」，核对总额与支付方式后收款。展示价不替代订单快照——落单金额由 `sp_create_order` 记录。
4. 支付提交后如果连接中断，属于**结果未知**：页面会按订单号回查支付状态，已成功则提示「已查库确认该订单支付成功，无需再次支付」，不会自动重写。

**状态口径**：`PENDING_PAYMENT` 待支付 → `PAID` 已支付 → `IN_PRODUCTION` 制作中 → `READY_FOR_PICKUP` 待取餐 / `READY_FOR_DELIVERY` 待配送 → `DELIVERED` / `PICKED_UP` → `COMPLETED` 已完成；取消走 `CANCELLED`。配送另经 `WAITING_PICKUP` 待认领、`DELIVERING` 配送中。

**出错时**：输入不合法 400、状态机不允许 409、越权 403，页面停在订单错误页并保留订单号，便于回查而不是重下。

## 7. 顾客端

从登录页点「顾客自助」，或直接打开 `/customer`。顾客按下面三步操作。

1. **开始点餐**（`/customer`）输入 11 位手机号。已有档案点「继续点餐」，首次使用点「注册顾客」。首次注册建立 `GUEST` 档案，初始积分为 0；已登记的手机号重复注册会沿用原档案。
2. **点餐菜单**（`/customer/menu`）用商品旁的加减按钮调整份数。套餐和额外单点的同款商品可以一起买，额外单点按单品计价。提交自取单后仍在菜单页，可查看订单号、取餐码和订单金额，也可以继续点餐。
3. **查我的订单**（`/customer/orders`）输入手机号可查看本浏览器下过或核对过的最近订单，最新的排在前面。换浏览器时，可以展开「用取餐码查单」，用手机号和 20 位取餐码找回单笔。结果显示当前状态，可点「刷新状态」跟进制作和取餐。待付款时可点「取消订单」，取消后系统会释放该单锁定的库存。已付款订单如需取消，请联系门店。

- 商品卡片显示 `sp_customer_list_products` 返回的名称、展示价与套餐内容。页面按份数估算金额，订单金额以存储过程返回的结果为准。
- 页面提示里的订单号与取餐码请顾客自己保存，不要发到公开渠道。
- 权限：`cust_app` 获得建档、点餐、查单、商品目录和取消订单五个顾客过程的 `EXECUTE`。自助取消时，数据库用手机号和取餐码核对订单归属与付款状态。
- 种子演示：手机号 `13900000001`，取餐码 `AFA86346930A4306A31A`，查到 `B-SEED-PICKUP-001`；种子顾客不是登录账号，不需要口令。

## 8. 常见问题

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| 登录提示「账号或口令不正确，或账号已停用」 | 没有 `ACTIVE` 的 `EmployeeAccount` 行，或口令错 | 找管理员核对账户与口令，不要用 `dbo` 试 |
| 页面提示「当前账号无权执行该操作」 | 该岗位没有该过程的 `GRANT`（`229`），或岗位不符（`51004`） | 换对应岗位的账号；不要靠改页面绕过 |
| 「数据与现有记录冲突」 | 名称/手机号重复，或唯一约束被撞 | 先查列表确认已有记录，再换值 |
| 「操作未完成，原因见提示」 | 过程里的业务规则没满足（状态机、数量、配额） | 按提示纠正输入；提示文案不透露库内细节 |
| 「系统暂时无法完成操作」 | 连不上实例、驱动缺失、证书不受信任、超时 | 检查 `.env` 与 SQL Server 服务；本机自签证书要 `TRUST_CERT=yes` |
| 控制台中文乱码 | 通常是 `sqlcmd` 显示层，不是库里的中文坏了 | 脚本加 `-f 65001`；证据用 `-o` 写文件 |
| 重启后要重新登录 | 没设 `KFC_SECRET_KEY`，每次启动现生成密钥 | 在 `.env` 里填固定值 |
| 提交后列表没变 | 页面重定向后有缓存或看的是旧筛选条件 | 刷新；仍不对就看提示条与日志 `request_id` |

## 9. 验收与自查入口

| 入口 | 期望 | 说明 |
| --- | --- | --- |
| `powershell -ExecutionPolicy Bypass -File tests/stage2/run-all.ps1 -Python .venv\Scripts\python.exe` | `RESULT: run-all files=7 failed=0`（120 条） | 七套汇总；可用 `-Python` 或 `$env:KFC_DB_PYTHON` 指定解释器 |
| `tests/stage2/auth/run_auth_tests.py` | 10 PASS | 登录、会话、守卫 |
| `tests/stage2/master/run_master_tests.py` | 36 PASS | 主数据域，假连接不连库 |
| `tests/stage2/orders/run_tests.py` | 20 PASS | 订单域，需 `--sql-server` |
| `tests/stage2/inventory/run_inventory_tests.py` | 12 PASS | 库存域 |
| `tests/stage2/customer/run_customer_tests.py` | 12 PASS | 顾客端三层，假连接 |
| `tests/stage2/api/run_api_tests.py` | 12 PASS | A 域 `/api/master`：列表、元数据、CSRF、错误体 |
| `tests/stage2/common/run_common_tests.py` | 18 PASS | 共享访问层：多结果集顺序、空集占位、错误冒泡、驱动池 |
| `sql/stage2/regression.sql` | 38 条（13a 10 + 13b 5 + 13b 8 + 13c 15） | 迁移提交后跑 |
| `tests/stage2/inventory-security/run_inventory_security_tests.py` | 15 PASS | 需已迁移的 v1.0 库，不并入上面七套 |
| `tests/stage2/check_app_common.py` | 9 条 | 连库冒烟：`PYTHONPATH=. KFC_DB_SERVER=... KFC_DB_TRUSTED_CONNECTION=yes KFC_DB_TRUST_CERT=yes python tests/stage2/check_app_common.py` |

测试入口的分母都是硬编码的，少跑一条或有 skip 都判失败——「绿了」必须是真的跑满。
