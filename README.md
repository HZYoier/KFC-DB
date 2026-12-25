# KFC-DB

以现实 KFC 为原型的门店经营数据库课程设计项目，贯穿 17 周共 4 个阶段，让同一套库从"记录业务"逐步建设为"支持经营分析与补货决策的应用"。

## 项目范围

覆盖门店从后台准备到补货闭环的完整经营链路，按业务主线分层建设：商品/BOM/促销等主数据、订单与支付、积分两段式、防超卖库存、补货建议与采购入库，以及后续的经营分析视角。**第一阶段关系数据库交付已完成**：可从空库一次部署表、约束、过程、视图、种子和岗位权限，并执行 A/B/C 三域验收。**第二阶段已交付**：ER 模型重建（2.1）的四类交付物已齐——三域子图与合并总图（25 实体 / 35 外键）、三域规范化分析、问题清单、A 的命名与情形验证，「数据库设计」一节五项已补全；迁移（2.2）已在本机真实库上从 v0.1 一次性推进到 v1.0，`run_migration` 在单个外层事务里串 `11a → 11b → 11c → 12`，交付 15 个过程与 58 个权限码（71 条角色授权），提交后 `regression` 38/0，迁移前后的关键查询对照见 [`result/stage2/a-migration-compare/`](result/stage2/a-migration-compare/)；应用开发（2.3）`app/common/` 访问层底座与各域 routes / service / dao 三层落地，主数据九实体维护页（店长视角）、订单岗位工作台、库存与权限页、顾客自助端均可用，七套应用测试 118/0（common 18 + auth 10 + master 36 + orders 20 + inventory 12 + customer 10 + api 12），A 域 12 张运行截图取自 v1.0 真实库。

## 第四阶段交付状态（教学 v3.0）

第四阶段交付已完成，数据库增量为 **v1.2 预测写回**、**v1.3 预测驱动补货回放**；本机展示主库 `KFC_DB` 保持 v1.1，实验在一次性/独立库复跑，不把合成采购写进主库。

- **自然语言转 SQL（第 14 周，A）**：实库模式上下文、15 题、两轮模板 `prompt-v1/v2`、DeepSeek 调用脚本、原始回答/元数据/基线执行/回滚探针/人工修订。两轮各 15/15 生成且可执行；严格完全正确首轮 10、次轮 13，次轮 Q05/Q14 的回退也如实保留，详见[两轮复核](docs/stage4/nl2sql-analysis.md)。
- **日销量数据集（第 15 周，B）**：`dbo.Stage4DailySales`、`feature_dataset.sql`、固定种子生成器与核对脚本；两套各 6 商品×90 天=540 行、前 72 天训练/后 18 天测试。已有订单导出只验证结算口径和零基线；合成模拟历史用于驱动补货，**不是实际门店销量**，见[数据说明](docs/stage4/dataset-notes.md)。
- **线性回归与写回（第 16 周，A/C/B）**：A 的纯标准库逐商品模型、C 的四张预测表与 `sp_write_prediction`；B 用同一脚本从库读取并产出两套模型归档，A 独立重跑逐字节一致并复算 216 条测试记录/12 个次日值。模拟数据六款次日预测取整为 `18/16/17/13/8/8`；已有订单训练窗无成交，六款均为 0 的诚实基线。
- **预测驱动补货（第 17 周，C/B）**：v1.3 `ReplenishmentFeedback` 与 `sp_replay_prediction_receipt` 只接受目标日同批完整成功预测，检查当批配方/库存快照后单事务收货；失败回滚后独立留反馈，并发同批只成功一次。真实六款链路鸡腿肉需求 50→建议 50→实收 50（40→90），薯条建议/实收 2550（1000→3550），其余四项建议 0 只记 `SKIPPED`，见 [C 联调验收](result/stage4/c-receipt/live-replay.md)。
- **收口材料**：[组级阶段报告](docs/stage4/reports/阶段报告.md)、[组内分工](docs/stage4/team-division.md)、[提交清单](docs/stage4/submission-manifest.md)、[展示材料与讲解稿](docs/stage4/presentation.md)、个人总结 [A](docs/stage4/a-course-summary.md)/[B](docs/stage4/b-course-summary.md)/[C](docs/stage4/c-course-summary.md)、[AI 使用记录](docs/AI使用记录.md)；一键打包脚本 `tools/build_stage4_submission.py`。

![训练预测与补货代码结构图](docs/stage4/prediction-pipeline.svg)

图：从已结算业务数据、日销量数据集、A 的训练预测脚本，到 C 的 v1.2 写回与 v1.3 补货回放；各层输入输出、状态和验证入口均可按图追溯。

### 第四阶段环境、输入输出与脚本顺序

- **新增依赖**：仍为 SQL Server 2022+（支持 `ISJSON(..., ARRAY)`；本机 2025 17.0）、Python 3.11+、`pyodbc 5.3.0` / ODBC Driver 18；特征/训练只用标准库。NL2SQL 调用为 `urllib`，需要本机 `.env.stage4`（`NL2SQL_PROVIDER=deepseek`、`NL2SQL_MODEL=deepseek-chat`、`DEEPSEEK_API_KEY`；也可改 anthropic/openai 兼容提供方）。该文件被忽略，真实 key 不入库、不进提交包；无 key 用 `--dry-run` 或直接复跑已归档检查。
- **输入→输出**：

| 流程 | 输入 | 输出/落点 |
| --- | --- | --- |
| NL2SQL | `docs/stage4/schema-context.md`、`questions.md`、`prompt-vN.md` | `result/stage4/nl2sql-roundN/Q01—Q15.txt/meta/prompt`、执行/探针/修订记录 |
| 数据集 | 已结算 `v_settled_sales_line`/订单、商品、BOM、日历、日初库存 | `dbo.Stage4DailySales`、`result/stage4/dataset/{full,train,test}.csv`、B 对账输出 |
| 训练预测 | 日销量表（正常）或归档 CSV（复现）；星期/周末/节假日、lag1—3、avg7 | JSON：`raw_qty/predicted_qty/rounded_qty`、8 系数、逐日测试实际/预测与 MAE/RMSE；`prediction_*` 四表 |
| 补货回放 | 同预测日同批同 `run_id` 的完整预测、当批配方/库存快照、调用原料 | 建议/采购/流水/审计 + `ReplenishmentFeedback`；零建议 SKIPPED，失败独立 FAILED |

- **实验库部署顺序**：已完成 v1.1 → B `sql/stage4/30b_daily_sales.sql`（建销量表并纳入结构摘要）→ C `sql/stage4/run_stage4.sql`（v1.2，31/32）→ `sql/stage4/33_restock_transaction.sql`（v1.3）→ `feature_dataset.sql` 发布数据 → 训练 `--test-days 18 --write` → 管理员回放 → 只读 `trace.sql`。`run_stage4`/`33` 面向名 `KFC_DB` 的实验库或仅在副本把 `USE` 目标换名；不要对展示库执行收货测试。

### 第四阶段复现入口

```powershell
# 0. 离线单测（12 项，不需要数据库/API key）
.\.venv\Scripts\python.exe -m unittest tests/stage4/test_train_predict.py -v

# 1. NL2SQL：无请求预检；真实两轮需本地 .env.stage4，已有证据无需重调
.\.venv\Scripts\python.exe -I tools\nl2sql.py --round 1 --dry-run
.\.venv\Scripts\python.exe -I tools\nl2sql.py --round 1
.\.venv\Scripts\python.exe -I tools\nl2sql.py --round 2
.\.venv\Scripts\python.exe tools\check_nl2sql.py --round 1
.\.venv\Scripts\python.exe tools\check_nl2sql.py --round 2

# 2. 从归档 CSV 离线复现 B 模型（真实训练走 --server/--database，默认读 dbo.Stage4DailySales）
.\.venv\Scripts\python.exe tools\train_predict.py --csv result/stage4/dataset/full.csv --test-days 18 --dataset-version b4-sim15026-20261208-E9605F56612BCFC5DAD50652 --out C:\Temp\a-sim-model.json
.\.venv\Scripts\python.exe tools\train_predict.py --csv result/stage4/b-settled/full.csv --test-days 18 --dataset-version b4-settled-20261208-1BC804B3072D1A978F6526DD --out C:\Temp\a-settled-model.json
#   两份重跑应与 result/stage4/dataset/b-model.json、b-settled/b-model.json 逐字节一致（A 已验证）。

# 3. 全新实验库全链（实例名/空闲库名替换成自己的；仅实验库，入口会实际提交收货）
$srv = 'localhost\MSSQLSERVER2'
.\.venv\Scripts\python.exe tools\b_stage4_lab.py --server $srv --database KFC_B4_LAB
.\.venv\Scripts\python.exe tools\build_week15_dataset.py --server $srv --database KFC_B4_LAB --catalog-db KFC_B4_LAB --output C:\Temp\kfc-week15-repro
.\.venv\Scripts\python.exe tools\train_predict.py --server $srv --database KFC_B4_LAB --test-days 18 --write --out C:\Temp\a-prediction.json
#   只读回放/并发回补验收入口：result\stage4\c-receipt\trace.sql、tests\stage4\c_live_replay.py；
#   完整参数见 docs\stage4\dataset-notes.md 与 result\stage4\c-receipt\live-replay.md。
```

重新生成模型/数据可能刷新同名文件或覆盖训练输出，复跑请先另存证据并输出到仓库外；SQL 回放会实际改变实验库库存，仅管理员在教学库执行。B 的 `tools/b_stage4_check.py` 自行创建未占用的 `KFC_B4_*` 库并注入故障，C 的 `tests/stage4/c_live_replay.py` 会提交并发收货，两者都不得指向展示主库。

## 目录结构

```text
KFC-DB/
├── README.md                    本文件：项目范围、业务角色、环境、复现步骤
├── .gitattributes               固定 result/stage1 与 stage2 下 *.txt 的换行，使登记的 SHA-256 可逐字节核对
├── sql/                         四阶段脚本，从 stage1/run_all.sql 开始
│   ├── stage1/                  第一阶段基线（v0.1，20 个脚本）
│   │   ├── run_all.sql          按固定顺序 :r 串联其余脚本，需从仓库根目录执行
│   │   ├── 00_create_database.sql   建库；检测到同名库主动报错停止，不覆盖已有数据
│   │   ├── 01 / 02 / 03         三域建表：主数据、订单、库存与权限
│   │   ├── 04 / 05 / 06         三域约束与 CRUD 过程
│   │   ├── 07a / 07b / 07c      三域视图与关键查询
│   │   ├── 08_roles_permissions.sql 角色与最小授权
│   │   ├── 09a ~ 09d            三域种子数据
│   │   ├── 10a / 10b / 10c      三域验收断言
│   │   └── contract_interface_check.sql   只读跨域接口契约检查（独立执行）
│   ├── stage2/                  第二阶段迁移（v0.1 -> v1.0）
│       ├── capture_baseline.sql 采集入口：批次协议、快照列契约与失败标记（C）
│       ├── baseline_a / b / c.sql   三域快照定义与抽取（各域属主）
│       ├── 11a / 11b / 11c_*.sql 三域迁移（A / B / C）：主数据 5 过程、订单 8 过程、库存与权限
│       └── 13a_master_regression.sql  A 域提交后回归（10 条：五条候选码反例 + 冻结事项 A/B/C）

│   ├── stage3/                  v1.1 可编程对象、事务与并发
│   └── stage4/                  日销量建表、训练数据、预测写回与补货事务
├── tools/                       自然语言查询、日销量生成、模型训练与联调
├── app/                         应用层（2.3）：访问层底座 app/common/ 与各域 routes/service/dao 三层
│   ├── common/                  底座：db（唯一连接与参数绑定）、tx、errors、log、config、csrf
│   ├── api/                     A 域 JSON 接口（/api/master 取数 / 提交、/api/csrf、/api/master/meta）
│   ├── master/                  主数据域（A）：routes / service / dao，模板在 app/templates/master/
│   ├── orders/                  订单域（B）：routes / service / dao
│   ├── inventory/               库存与权限（C）：routes / service / dao
│   └── auth/                    登录 / 身份 / 顾客自助（C）
├── tests/stage2/                应用侧冒烟与集成脚本
├── requirements.txt             Python 依赖，写精确版本（Flask / pyodbc）
├── demo_launcher.py             演示一键启动：检测实例/数据库、缺库建 v1.0、起应用并开浏览器
├── start_demo.cmd / start_demo.sh  一键启动包装：调用 demo_launcher.py
├── config.example.env           连接配置示例；复制为 .env 后按本机改，.env 不入库
├── docs/                        设计与验收文档（90 份：顶层 7 + stage1/ 7 + stage2/ 34 + stage3/ 14 + stage4/ 19 + er/ 9）
│   ├── 主数据 / 订单履约 / 库存权限数据字典.md      三份字段级数据字典
│   ├── 业务流程.md               业务主线 8 步（含异常路径）
│   ├── 数据边界清单.md           进库 / 不进库边界与灰色地带取舍
│   ├── 角色与职能清单.md         7 个业务角色的职责与映射
│   ├── AI使用记录.md             AI 协作过程记录
│   ├── stage1/                  第一阶段交付文档（7 份）
│   │   ├── 阶段报告.md           总报告：设计思路、实验过程、实验总结
│   │   ├── a / b / c-stage-report.md   三份成员分工报告
│   │   ├── test-report.md        完整测试报告：环境、结果、E2E 结论、三次独立复验
│   │   ├── cross-domain-interface-contract.md   A/B/C 之间冻结的接口契约
│   │   └── three-person-implementation-plan.md  第一阶段协作实施计划与分工总览
│   ├── stage2/                  第二阶段过程文档（34 份，索引见 stage2/README.md）
│   │   ├── README.md                目录索引：按用途分组，阶段报告置顶
│   │   ├── reports/                 组级阶段报告 + 三份成员报告（A / B / C）：审核先看这里
│   │   ├── three-person-implementation-plan.md  第二阶段计划与分工：ER 重建、规范化与迁移、应用开发
│   │   ├── source-requirements.md   教学要求核对：65 项逐条编号与落点
│   │   ├── open-issues.md           跨域开放问题：状态与决议的唯一入口
│   │   ├── application-contract.md  第二阶段跨域接口契约（§2 定于 2026-11-03 冻结）
│   │   ├── a-* / b-* / c-*.md       三域问题清单、规范化分析与交接材料
│   │   ├── naming.md                命名口径：对象形状、表名与字典对照、5 条偏差登记
│   │   ├── business-rule-mapping.md 联系两端基数与实现机制的映射（B 主笔）
│   │   ├── refactoring-design.md、transaction-boundaries.md  重构方案与事务边界
│   │   ├── access-layer-contract.md 访问层四个签名、参数定型与错误码映射（2.3 底座）
│   │   └── project-structure.svg   项目结构图：仓库结构 + 运行时分层与调用链（A）
│   ├── stage3/                  第三阶段计划、口径、报告与验收（14 份）
│   │   ├── three-person-implementation-plan.md  过程/函数、触发器、递归与事务、并发控制分工
│   │   ├── sales-semantics.md   已结算销售、日期边界、折扣政策与行分摊（2026-11-12 冻结）
│   │   ├── source-requirements.md  第 10—13 周要求编号与落点（C）
│   │   ├── open-issues.md       第三阶段跨域开放问题 S3-01—S3-07（C）
│   │   ├── concurrency.md       并发实验的现象、数据、原因与改进（C）
│   │   ├── procedure-vs-function.md  过程/函数职责边界（B）
│   │   ├── test-report.md       第三阶段测试报告
│   │   ├── submission-manifest.md 教学 v2.0 提交清单（代码/结果/报告映射）
│   │   ├── team-division.md     第三阶段组内分工
│   │   ├── reports/a-stage3-report.md  A 域第三阶段报告
│   │   ├── reports/b-stage3-report.md  B 域第三阶段报告
│   │   ├── reports/c-stage3-report.md  C 域第三阶段报告
│   │   ├── reports/阶段报告.md         第三阶段组级阶段报告
│   │   └── week12-handoff.md    第 12 周讲解核对后的三条结论与 B/C 行动项（A）
│   ├── stage4/                  第四阶段协作与验证（19 份）
│   │   ├── three-person-implementation-plan.md  自然语言转 SQL、销量数据集、预测与补货闭环分工
│   │   ├── schema-context.md    实际表/字段/主外键/业务口径
│   │   ├── questions.md         12—15 个自然语言问题与核对方法
│   │   ├── prompt-v1.md         初版 NL2SQL 提示模板
│   │   ├── prompt-v2.md         优化提示模板
│   │   ├── nl2sql-analysis.md   两轮对照
│   │   ├── dataset-notes.md     B 的日销量说明与复现步骤
│   │   ├── b-validation.md      B 的联调记录与验证
│   │   ├── b-course-summary.md     B 的个人课程总结（从联调记录第五节原文独立成篇）
│   │   ├── c-nl2sql-inventory-review.md  C 的库存域问题复核（Q11—Q14）
│   │   ├── c-prediction-writeback.md     C 的 v1.2 预测写回接口
│   │   ├── c-week17-handoff.md / c-course-summary.md  C 的第17周交接与课程总结
│   │   ├── a-course-summary.md / team-division.md     A 的课程总结与组内分工
│   │   ├── submission-manifest.md       最终提交映射
│   │   ├── presentation.md              展示材料与逐页讲解稿
│   │   ├── prediction-pipeline.svg      训练预测与补货代码结构图
│   │   └── reports/阶段报告.md           组级阶段报告（设计/实验/总结）
│   └── er/                      ER 图源文件与图例（9 份）
│       ├── legend.md                端点符号与画法口径
│       ├── a-master.drawio / .svg   主数据与定价域子图（16 实体 16 联系）
│       ├── b-order.drawio / .svg    订单与履约域子图（9 实体 10 联系）
│       ├── c-inventory-security.drawio / .svg   库存权限域子图（12 实体 14 联系）
│       └── stage2-model.drawio / .svg           合并总图（25 实体 35 联系，C 交付）
└── result/                      执行证据（349 个文件：stage1/ 31 + stage2/ 101 + stage3/ 92 + stage4/ 124 + 本目录 README）
    ├── stage1/                  第一阶段证据：三机整跑、契约检查、对象清点、操作截图
    │   ├── README.md            证据清单：逐文件说明与全部 SHA-256
    │   ├── full-test-*.txt      三台机器各自从空库整跑的完整原始输出
    │   ├── contract-check-*.txt 跨域接口契约检查输出
    │   ├── object-inventory-2026-10-01.txt   对象数量清点
    │   ├── receiving-*-c-2026-10-01.txt      收货链不变量与边界断言（成员 C）
    │   ├── regression-c-2026-10-01.txt       夹具链回归汇总（成员 C）
    │   ├── full-test-summary-2026-10-01.png  结果摘要图
    │   └── a-*.png              19 张操作截图：建库、CRUD、关键查询、越权、非法数据、权限
    ├── stage2/                  第二阶段证据：ER 复核、规范化校验、三机整跑原始输出
        ├── a-master-ui/              A 主数据页面截图（v1.0 真实库，2026-11-09）
        ├── a-migration-compare/      A 迁移前后关键查询逐行对照：只读脚本 + 原始输出
        ├── a-api/                    A 域 /api/master 实库探针输出：取数、令牌、错误体
        ├── b-orders-ui/              B 订单岗位工作台页面截图
        └── scripts/                  一次性校验脚本（B/C 为主，路径常量待按 OI-20 处理）
    ├── stage3/                  事务、并发、报表、完成时间约束回归
    └── stage4/                  两轮 SQL、两套日销量、模型输出、库存与反馈追溯
```

![项目结构图](docs/stage2/project-structure.svg)

上图左半是上面的目录树，右半是运行时分层与调用链；域配色沿用合并 ER 总图（A 蓝 / B 黄 / C 绿）。三个域均已交付，2026-11-09 真实迁移提交 v1.0、`regression` 38/0、七套应用测试 118/0。

第一阶段部署入口为 `sql/stage1/run_all.sql`。第四阶段联调还会读取 `result/stage4/` 中的两轮 SQL 和 C 的数据检查程序。

## 业务角色

第一阶段落地 7 个业务角色，一律通过数据库角色授权，不向个人账号或业务角色开放任何表级写权限——所有业务写入只经存储过程完成。

| 角色 | 数据库角色名 | 职责 |
| --- | --- | --- |
| 店长 | `role_store_manager` | 主数据维护（商品、分类、BOM、套餐、促销、会员等级）、补货审批、角色分配 |
| 值班经理 | `role_shift_manager` | 库存与预警查看、补货建议提交、外送调度 |
| 收银员 | `role_cashier` | 下单与收款 |
| 厨师 | `role_chef` | 开始/完成制作 |
| 配餐员 | `role_packer` | 出餐、打包、取餐 |
| 骑手 | `role_rider` | 配送确认 |
| 服务员 | `role_waiter` | 只读 |

完整清单（含顾客侧角色与系统自动行为）见[角色与职能清单](docs/角色与职能清单.md)；权限的划分口径与正反例见[第一阶段阶段报告](docs/stage1/阶段报告.md) §1.6。

## 环境

- 数据库平台：SQL Server 2025（17.0，兼容级别不低于 130）
- 已验证实例（三台机器各自从空库整跑，结论一致）：`localhost\MSSQLSERVER2`（Developer Edition）、`.\SQLEXPRESS`（Express Edition）、`localhost`（`@@SERVERNAME` = `DESKTOP-TSLV34Q`，Express Edition）
- 登录方式：Windows 身份验证；部署账号需要建库权限
- 客户端：`sqlcmd`（ODBC Driver 18）或启用 SQLCMD Mode 的 SSMS
- 应用侧（2.3）：Python 3.11 以上（本机 3.13.12）+ `pip install -r requirements.txt`（Flask 3.1.3 / pyodbc 5.3.0）；三台机器装同一个 **Microsoft ODBC Driver 18 for SQL Server**，驱动名写进 `.env` 的 `KFC_DB_DRIVER`，不依赖系统默认驱动
- 连接配置从环境变量读，仓库只有 `config.example.env` 的形状；复制为 `.env` 后填本机实例名，`.env` 与 `.venv/` 均不入库

> 下文命令中的 `-S` 一律写作 `localhost\MSSQLSERVER2`；实际执行时换成自己的实例名即可，脚本与实例名无关。

## 整体链路

后台准备 → 顾客点餐计价 → 下单支付 → 后厨制作 → 交付配送 → 终态积分/库存处理 → 补货闭环

详细到每一步的状态迁移与数据写入见 [业务流程](docs/业务流程.md)。

## 数据库设计（第二阶段）

> 对应阶段作业要求的五项：ER 图、依赖分析、更新异常分析、范式分析、分解方案。本节只给结论与汇总表，逐表证据见各域分析文件。口径依据 v0.1（第一阶段交付版），v1.0 迁移完成后随 2.2 收口更新。

### ER 图

v0.1 的 25 张表还原为 **25 个实体、35 条物理外键**，按域拆成三张子图再合并为总图。端点只表达结构基数，业务上必需而结构不保证的约束写进联系标签（口径见 [ER 图例](docs/er/legend.md)）。

| 子图 | 实体 | 联系 | 文件 |
| --- | --- | --- | --- |
| 主数据与定价（A） | 16（10 本域 + 6 跨域灰实体） | 16 | [a-master.drawio](docs/er/a-master.drawio) / [.svg](docs/er/a-master.svg) |
| 订单与履约（B） | 9（5 本域 + 4 跨域灰实体） | 10 | [b-order.drawio](docs/er/b-order.drawio) / [.svg](docs/er/b-order.svg) |
| 库存权限（C） | 12（10 本域 + 2 跨域灰实体） | 14 | [c-inventory-security.drawio](docs/er/c-inventory-security.drawio) / [.svg](docs/er/c-inventory-security.svg) |
| 合并总图（C） | 25（A 10 / B 5 / C 10） | 35 | [stage2-model.drawio](docs/er/stage2-model.drawio) / [.svg](docs/er/stage2-model.svg) |

![合并 ER 总图](docs/er/stage2-model.svg)

三张子图与本总图的对照已由 C 脚本核过：25 实体、35 条物理外键（A 9 / B 10 / C 16）全覆盖，联系标签带 `BR-01`–`BR-35` 业务规则编号，结构判据与几何判据 103 项 0 失败（证据 `result/stage2/stage2-model-check-2026-10-27.txt`）。

![主数据与定价域 ER 子图](docs/er/a-master.svg)

### 依赖分析

主数据域 10 张表的候选码与逐表函数依赖见 [a-normalization](docs/stage2/a-normalization.md) §2–§3。两处需要单独说明：

- **`MemberLevel.threshold_points` 是业务候选码，但只有过程在保证**：现有过程用 `WITH (UPDLOCK, HOLDLOCK)` 查重后抛 `51005`，没有声明式唯一约束。2.2 补 `UQ_MemberLevel_threshold_points`。
- **`Customer.current_points` 是「期初余额 + `PointLedger` 增量」**（PENDING 不计、EFFECTIVE 计一次、VOIDED 只能由 PENDING 转入），不是从零开始的流水加总——种子给两位顾客写了 500 / 1500 期初而没有对应流水。保留物化的口径与 `SalesOrder.total_amount` 相同：读多写少、只允许经过程写入，`08` 对该列已有列级 `DENY`。

库存权限域 10 张表的候选码与函数依赖见 [c-normalization](docs/stage2/c-normalization.md) §2–§3，两处容易读错：**`job_code` 与 `BusinessRole.role_code` 不是同一件事**（前者是员工岗位，后者是业务角色字典，映射由过程白名单保证），**可售量、未收数量、低库存布尔值都不落列**（视图现算，避免「两处数量必须同步」）——派生值一旦物化就多出一个必须手工维护的事实。

| 域 | 候选码现状 | 结论 | 证据 |
| --- | --- | --- | --- |
| 主数据 | 10 个主键（3 个复合）、1 个 `UNIQUE`、1 个过滤唯一索引；6 张表无声明式候选码（4 张业务唯一未声明、2 张无自然键） | 2.2 补 5 个唯一约束；`Promotion` / `PromotionProductRule` 不补 | [a-normalization](docs/stage2/a-normalization.md) §4.6 |
| 订单 | 5 个单列主码；4 个非空唯一约束，另有可空的取餐码过滤唯一；14 个 `CHECK`；`SalesOrder.order_no` 也是候选码，`Payment` / `Delivery` / `PointLedger` 各有 `(order_id)` 候选码 | 见 [b-normalization](docs/stage2/b-normalization.md)：`(order_id, product_id)` 不唯一，不构成候选码 | [b-normalization](docs/stage2/b-normalization.md) |
| 库存权限 | 10 个主键（3 个复合）、4 个 `UNIQUE`、1 个过滤唯一索引；`PurchaseOrder.replenishment_suggestion_id` 是业务候选码但未声明 | 2.2 补 1 个唯一约束（`UQ_PurchaseOrder_replenishment_suggestion_id`）；`RolePermission` 的复合码含部分依赖，另行拆分（`Permission` + 映射）；其余 8 表不动 | [c-normalization](docs/stage2/c-normalization.md) §4、§5.6 |

### 更新异常分析

逐表按插入 / 修改 / 删除三类检查。主数据域 10 张表**均不存在更新异常**：单属性代理键决定其余列，3 张全码关联表无部分依赖，没有需要冗余维护的非码属性。容易被误判为冗余的四处，已用种子数据反例证明是互异事实而非冗余：

| 疑似冗余 | 反例 | 实际语义 |
| --- | --- | --- |
| 一个商品只属一个分类 | 商品 3（薯条）同属分类 2（主）与分类 1 | 多对多归属，删一处不影响另一处 |
| 同名原料用量固定 | 生菜在商品 1 / 2 / 6 的用量为 30 / 20 / 120 | 用量随「商品 × 原料」变化，是 `ProductBom` 的事实 |
| 套餐子项数量恒为 1 | 套餐 5 的子项数量为 1 / 1 / 2 | 数量是 `ComboComponent` 的事实 |
| 同一时段只能有一条促销规则 | 规则 1、2 同窗不同优先级 | 窗口不唯一，规则行才是事实 |

订单域的三类异常集中在「派生值没跟着改」：手工改单价或数量却不维护总额、改积分倍率却不重算 `point_delta`、删除最后一条售卖项或流水都会破坏一致性。避免机制是正常过程 + 岗位禁止直接 DML 挡住这些入口，而不是声称 DBA 任意写入也安全（逐表例子见 [b-normalization](docs/stage2/b-normalization.md)§3）。库存权限域**九张表无冗余、无更新异常**，三类异常只集中在 `RolePermission`：权限名无法脱离授权行独立存在（插入异常）、改一个权限码的展示名要更新该码的全部授权行且漏改不报错（修改异常）、删掉某码最后一条授权行名称随之丢失（删除异常）——根因是 `permission_code → permission_name` 部分依赖于复合码，2.2 拆出 `Permission` 表解决。其余表若有一致性风险，缺的也是**约束**不是范式：`PurchaseOrder` 未声明业务候选码，绕过过程可插第二张同建议单采购单（[c-normalization](docs/stage2/c-normalization.md)§3.4、§4、§5.6）。

### 范式分析

| 域 | 表数 | 范式判定 | 依据 | 证据 |
| --- | --- | --- | --- | --- |
| 主数据 | 10 | 全部通过 1NF / 2NF / 3NF，均达 BCNF | 决定因素均为候选码；复合主码表无部分依赖；无传递依赖 | [a-normalization](docs/stage2/a-normalization.md) §3、§4 |
| 订单 | 5 | 单值列满足 1NF、无部分依赖；`PointLedger` 严格说未达 3NF，按受控反规范化保留 | 已识别的候选码均为单列；`PointLedger` 存在非超码决定因素 `(实付快照, 倍率快照) → point_delta`，且 `point_delta` 非主属性 | [b-normalization](docs/stage2/b-normalization.md) |
| 库存权限 | 10 | 9 表达 BCNF；`RolePermission` 仅达 1NF，拆分为 `Permission` + 授权映射后达 BCNF | 决定因素均为候选码；`RolePermission` 存在对复合码真子集的部分依赖 `permission_code → permission_name`，且 `permission_name` 非主属性；`AuditLog.detail_json` 是有意的反规范化，不影响范式判定 | [c-normalization](docs/stage2/c-normalization.md) §3、§4 |

三条与课程口径对齐的判断：

- **2NF 按所有候选码检查，不只看主键**：三张复合主码表（`ProductCategory`、`ProductBom`、`ComboComponent`）各有一个非主属性（`is_primary` / `usage_qty` / `quantity`），都由整个复合码决定，两个方向都有种子反例，因此不是部分依赖。
- **3NF 看决定因素，不等同于「样例里没有重复值」**：`Customer.member_level_id` 形似传递依赖（顾客 → 等级 → 倍率），但等级停用会把该列置空（`04:1326`–`1332`）、升级也不回溯（`04:86`–`95`），故 `current_points → member_level_id` 不成立。
- **过滤唯一索引不是函数依赖**：`UQ_ProductCategory_is_primary`（每个商品至多一条主分类）是约束，不产生候选码。

### 分解方案

**主数据域不做拆分，也不做合并。** 10 张表各承载互异事实：4 张字典（分类 / 等级 / 原料 / 商品）、3 张复合主码关联（商品—分类 / 商品—原料 / 套餐—子项）、1 张实体（顾客）、2 张促销（活动头 / 规则行）。合并任何一对关联表都会同时丢掉两者各自的复合主码语义，并让「同一商品既是某套餐子项、又有自己的 BOM」无法表达——商品 1 正是这种情形。

唯一形似冗余的 `Customer.current_points` 与 `PromotionProductRule` 的同窗多行，均不构成表内函数依赖违规，按「保留并写出分析证据」的口径处理，不拆表。

订单域与库存权限域另计，不能把主数据域的结论扩成全库：订单域保留五张表与历史快照、总额、积分事件值，对公式值给出可分解的论证但不建金额倍率目录（[refactoring-design](docs/stage2/refactoring-design.md)）；库存权限域唯一要拆的是 `RolePermission`：`(business_role_id, permission_code) → permission_name` 让权限名跟着授权行走，2.2 拆成 `Permission`（权限目录）+ 保留的授权映射，无损连接与依赖保持的论证、迁移与回归影响见 [c-normalization](docs/stage2/c-normalization.md) §4（C 主笔），全库其余 24 张表不拆不并。

课程要求演示的「商品 → 类别 → 类别名」传递依赖在本项目中**不成立**（一个商品可属多个分类，见上表反例），因此也不存在由此产生、需要靠分解消除的异常。若教学需要独立演示分解，另建一张独立关系示例，不改动本项目结构；该示例随重构方案落 `docs/stage2/refactoring-design.md`（B 主笔）。

## 复现步骤

1. 确认目标实例中不存在 `KFC_DB`。为防误覆盖，建库脚本检测到同名数据库会主动停止。
2. 在仓库根目录执行：

   ```powershell
   sqlcmd -S "localhost\MSSQLSERVER2" -E -N o -C -f 65001 -b -i "sql/stage1/run_all.sql"
   ```

3. 成功日志应包含：
   - `RESULT: pass=13 fail=0`（A 域）
   - `RESULT: pass=15 fail=0`（B 域）
   - `RESULT: pass=18 fail=0`（C/权限与集成域）
4. 可另行执行只读接口检查：

   ```powershell
   sqlcmd -S "localhost\MSSQLSERVER2" -E -N o -C -f 65001 -b -i "sql/stage1/contract_interface_check.sql"
   ```

完整执行证据见 [`result/`](result/)，实验过程与结论见 [第一阶段测试报告](docs/stage1/test-report.md) 和 [第一阶段成员 B 报告](docs/stage1/b-stage-report.md)。

### 第二阶段：迁到 v1.0 并启动应用

前提：v0.1 已按上面三步整跑通过，应用**停写**并已备份。依次执行（仓库根目录）：

```powershell
sqlcmd -S "localhost\MSSQLSERVER2" -E -N o -C -f 65001 -b -i "sql/stage2/capture_baseline.sql" -v SourceBaseline="<v0.1 提交号>" -v ConfirmAppStopped=YES
sqlcmd -S "localhost\MSSQLSERVER2" -E -N o -C -f 65001 -b -I -i "sql/stage2/run_migration.sql"
sqlcmd -S "localhost\MSSQLSERVER2" -E -N o -C -f 65001 -b -I -i "sql/stage2/regression.sql"
```

- 第二步在**一个外层事务**里串 `11a → 11b → 11c → 12`，任一步失败整体回滚，库仍是 v0.1（预检码 `53500`–`53503`）。
- 第三步必须在提交后跑，按 `SchemaVersion('v1.0')` 取批次号，期望 **38 条**（`13a` 10 + `13b` 5 + `13b` 8 + `13c` 15）。
- 应用侧：复制 `config.example.env` 为 `.env` 填本机实例名，`python run.py` 启动；本机演示可直接跑 `start_demo.cmd`（Windows）或 `./start_demo.sh`（Git Bash）。它会检测 SQL Server 实例与 `KFC_DB`，缺库时按 `sql/stage1/run_all.sql → capture_baseline → run_migration` 建到 v1.0，再启动应用并打开浏览器；`--check` 只检测、`--no-bootstrap` 禁止自动建库、`--server` 指定实例。若仓库本地存在被忽略的 `.demo/cust_app.txt`，启动器会加载顾客端共享凭据，`/customer` 可直接演示（下单卡片显示商品名称、展示价与套餐内容，查单返回订单商品摘要）；没有该文件时顾客端按设计 fail closed。它不会安装 SQL Server 实例，也不会替员工设口令。员工必须用**自己的数据库登录**（管理员按 `sql/stage2/provision_employee.template.ps1` 建），操作步骤见[操作手册](docs/stage2/user-manual.md)。
- 测试汇总入口：`powershell -ExecutionPolicy Bypass -File tests/stage2/run-all.ps1`（默认 `conda run -n py_env3.11`，可用 `-CondaEnv` 或 `-Python` 改；没有 conda 的环境按 `tests/stage2/{common,auth,master,orders,inventory,customer,api}` 各自的 `run_*` 入口跑，见 OI-17）。七套的期望是 **121/0**、汇总行 `RESULT: run-all files=7 failed=0`。

迁移协议与回滚细则见[迁移指南](docs/stage2/migration-guide.md)；A 域的实测结果见[第二阶段 A 报告](docs/stage2/reports/a-stage2-report.md)。

## 实现口径：两处容易误读的取舍

- **没有删除过程，删除一律用状态表达。** 商品 / 原料 / 分类 / 会员等级的"删除"是停用（`status = 'INACTIVE'`），订单是取消（`order_status = 'CANCELLED'`），员工离职是停用账号；全库没有任何 `sp_delete_*`。理由是订单、积分流水、库存流水与审计日志都要能追溯，物理删除会让"删除异常"的分析对象本身消失。仅有的三处物理 `DELETE` 都属于"整体替换 / 撤销"，不是删业务实体：`sp_set_product_bom` 与 `sp_set_combo_component` 先删后插同一商品 / 套餐的关联行，`sp_revoke_employee_business_role` 撤掉一行角色映射；三处都在同一事务里先取 before 快照写进 `AuditLog`，删的只是配置关联，不碰业务事实。
- **页面以服务端渲染为主，A 域另有一层 JSON 接口。** 除商品页外，各实体页仍是"浏览器提交带 CSRF 令牌的表单、服务端返回整页"；商品页的取数与提交已改走 `app/api/` 的 `/api/master`：`GET /api/master/<entity>` 取列表（可带 `?status=`），`POST /api/master/<entity>/<action>` 提交动作（JSON 体 + `X-CSRF-Token` 头），另有 `GET /api/master/meta` 与 `GET /api/csrf`。接口层不另写一套校验，入参转成表单同形的字符串后交给同一个 `service`，配方 / 套餐子项的 JSON 数组也转回"每行一条 id 数量"的原文，因此页面与接口走的是同一批存储过程、同一套九类错误码。失败时页面路由把错误渲染回同一页，接口层与全局处理器返回 `{code, message, request_id}`。接口契约仍冻结在存储过程层（[跨域接口契约](docs/stage2/application-contract.md)），`/api` 只是 A 域页面对它的调用方式之一，不新增过程、不新增错误码。

## 文档索引

- [**第一阶段阶段报告**](docs/stage1/阶段报告.md) — 总报告：经营场景与数据边界、表设计（主码 / 候选码 / 外码）、角色与权限正反例、部署与验收
- [角色与职能清单](docs/角色与职能清单.md) — 后台/作业/顾客侧角色 + 系统自动行为，供后续 role.sql / 权限设计
- [数据边界清单](docs/数据边界清单.md) — 进/不进库边界与灰色地带取舍
- [业务流程](docs/业务流程.md) — 业务主线 8 步（含异常路径），建库与设计依据
- [跨域接口契约](docs/stage1/cross-domain-interface-contract.md) — 三域之间的冻结接口：对象名、参数顺序与类型、返回列、种子常量，以及只读检查器 `sql/stage1/contract_interface_check.sql` 的校验口径
- [第一阶段三人协作实施计划](docs/stage1/three-person-implementation-plan.md) — 对象、接口、角色和验收标准
- [第二阶段三人协作实施计划](docs/stage2/three-person-implementation-plan.md) — ER 重建、规范化迁移与应用开发分工；含员工数据库身份、岗位查询接口、原子迁移/恢复、文件属主和修订自查。2.2 迁移与应用层已按该计划实施（v1.0 迁移脚本、`app/` 三层与测试入口已交付）
- [第三阶段三人协作实施计划](docs/stage3/three-person-implementation-plan.md) — 第 10—13 周的过程与函数、触发器与窗口函数、递归与业务事务、并发控制分工；v1.1 只做加法。第 12、13 周讲解均已核对；教学版本 v2.0 对应本仓 `SchemaVersion('v1.1')`
- [第三阶段销售与折扣语义](docs/stage3/sales-semantics.md) — 已结算口径（`PICKED_UP`/`COMPLETED`）、日期闭区间、会员折扣与满减下限、行级分摊与残差规则；2026-11-12 冻结，统计对象与测试的唯一口径来源
- [第三阶段第 12 周交接](docs/stage3/week12-handoff.md) — 递归查询保留套餐树、订单事务改以 `sp_finish_production` 实扣、补货重复收货拒绝；B/C 行动项与依据
- [第四阶段三人协作实施计划](docs/stage4/three-person-implementation-plan.md) — 第 14—17 周自然语言转 SQL、销量数据集、线性回归预测与预测驱动补货分工；第 14—17 周讲解均已核对，含预测补货闭环、全项目总结与提交要求
- **第四阶段（教学 v3.0）**：[组级阶段报告](docs/stage4/reports/阶段报告.md)、[组内分工](docs/stage4/team-division.md)、[提交清单](docs/stage4/submission-manifest.md)、[NL2SQL 两轮分析](docs/stage4/nl2sql-analysis.md)、[模式上下文](docs/stage4/schema-context.md)、[问题清单](docs/stage4/questions.md)、[prompt-v1](docs/stage4/prompt-v1.md)/[prompt-v2](docs/stage4/prompt-v2.md)、[C 的库存域复核](docs/stage4/c-nl2sql-inventory-review.md)、[B 数据说明](docs/stage4/dataset-notes.md)、[B 联调记录](docs/stage4/b-validation.md)、[B 个人总结](docs/stage4/b-course-summary.md)、[C 写回接口](docs/stage4/c-prediction-writeback.md)、[C 回补验收](result/stage4/c-receipt/live-replay.md)、[C 第17周交接](docs/stage4/c-week17-handoff.md)、[A 预测复核](result/stage4/prediction/README.md)、[展示材料](docs/stage4/presentation.md)、[预测补货代码结构图](docs/stage4/prediction-pipeline.svg)、[A](docs/stage4/a-course-summary.md)/[B](docs/stage4/b-course-summary.md)/[C](docs/stage4/c-course-summary.md) 个人总结
- 第三阶段过程文档：[教学要求核对](docs/stage3/source-requirements.md)（R10/R11/R3 编号与落点）、[跨域开放问题](docs/stage3/open-issues.md)（S3-01—S3-07）、[并发实验](docs/stage3/concurrency.md)（锁等待、隔离级别、死锁与改进）、[过程与函数边界](docs/stage3/procedure-vs-function.md)、[B 正式收尾与权限回执](result/stage3/b-closeout-2026-11-28.md)、[A 域阶段报告](docs/stage3/reports/a-stage3-report.md)、[B 域阶段报告](docs/stage3/reports/b-stage3-report.md)、[C 域阶段报告](docs/stage3/reports/c-stage3-report.md)、[组级阶段报告](docs/stage3/reports/阶段报告.md)、[测试报告](docs/stage3/test-report.md)、[组内分工](docs/stage3/team-division.md)、[提交清单](docs/stage3/submission-manifest.md)
- [**第二阶段组级阶段报告**](docs/stage2/reports/阶段报告.md) — 总报告：2.1 ER 重建、2.2 规范化与真实迁移、2.3 应用开发的设计与实现，27 张运行截图逐图标注执行步骤，附测试数字、限制与证据索引
- 第二阶段过程文档（[目录索引](docs/stage2/README.md)：按用途分组，阶段报告置顶）：[操作手册](docs/stage2/user-manual.md)（启动、迁移顺序、七岗位与顾客端入口、全部可用界面的操作步骤）、[教学要求核对](docs/stage2/source-requirements.md)（三份讲解 65 项编号与落点）、[跨域接口契约](docs/stage2/application-contract.md)（§2 八写六查已冻结，§2.4 四个查询/注册接口 2026-11-01 补入；§1 顾客端 `§1.7` 四条联合边界 2026-11-06 定稿、§1 冻结；四个顾客过程已随 `11a`/`11b` 交付并经 `cust_app` 实调（2026-11-24 增补商品目录））、[跨域开放问题](docs/stage2/open-issues.md)（OI-01–OI-21 的状态与决议唯一入口）、[业务规则映射](docs/stage2/business-rule-mapping.md)（35 条外键的基数与实现机制）、[重构方案](docs/stage2/refactoring-design.md)、[事务边界](docs/stage2/transaction-boundaries.md)、[访问层接口](docs/stage2/access-layer-contract.md)（`app/common/` 的五个签名、多结果集口径与错误码映射）
- 三域分析：[A 域](docs/stage2/a-issues.md)问题清单 / [规范化](docs/stage2/a-normalization.md)、[B 域](docs/stage2/b-issues.md)问题清单 / [规范化](docs/stage2/b-normalization.md)、[C 域](docs/stage2/c-issues.md)问题清单 / [规范化](docs/stage2/c-normalization.md)、[命名口径](docs/stage2/naming.md)
- [ER 图](docs/er/) — [图例](docs/er/legend.md)与三域子图（[主数据](docs/er/a-master.svg)、[订单](docs/er/b-order.svg)、[库存权限](docs/er/c-inventory-security.svg)）；合并总图（25 实体 35 联系）
- [主数据数据字典](docs/主数据数据字典.md)、[订单履约数据字典](docs/订单履约数据字典.md)、[库存权限数据字典](docs/库存权限数据字典.md)
- [第一阶段测试报告](docs/stage1/test-report.md)
- 第二阶段成员报告：[组级阶段报告](docs/stage2/reports/阶段报告.md)（合并总述）、[成员 A](docs/stage2/reports/a-stage2-report.md)（主数据、定价与会员）、[成员 B](docs/stage2/reports/b-stage2-report.md)（订单、支付与履约）、[成员 C](docs/stage2/reports/c-stage2-report.md)（迁移、权限、库存与顾客应用）
- 第一阶段成员分工报告：[成员 A](docs/stage1/a-stage-report.md)（主数据与定价）、[成员 B](docs/stage1/b-stage-report.md)（订单与履约）、[成员 C](docs/stage1/c-stage-report.md)（库存、权限与集成）
- [AI使用记录](docs/AI使用记录.md)
