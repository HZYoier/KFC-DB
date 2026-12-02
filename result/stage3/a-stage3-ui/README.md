# A 域第三阶段运行截图（v1.1 实机）

> 属主：A。环境：本机 `localhost`，SQL Server 2025 Express 17.0.1000.7，`KFC_DB` 已由正式 `run_stage3.sql` 迁移到 v1.1（64 权限码 / 78 角色映射）。
> 员工账号：演示店长 `demo_store_manager`（`STORE_MANAGER`，`store_manager` 业务角色，身份页 45 个权限码）。
> 截图方式：Flask test client 以该账号登录，保存页面 HTML（模板内联样式），再用 Edge headless 渲染 PNG；登录页未填口令，HTML 中未保存会话 cookie 或明文口令。

## 文件

| 文件 | 内容 |
| --- | --- |
| `a-stage3-ui-01-login.png` | 登录页；未填写口令，右侧有顾客自助入口 |
| `a-stage3-ui-02-identity.png` | 店长身份页；显示 `store_manager`、45 个权限码和销售报表入口 |
| `a-stage3-ui-03-master-product.png` | A 域主数据商品页；6 个商品来自 v1.1 真实库 |
| `a-stage3-ui-04-reports-sales.png` | 销售报表；2026-10-01 至 10-31，订单 2 / 销量 2 / 金额 28.90 |
| `a-stage3-ui-05-v1.1-migration.png` | 正式 `run_stage3` 输出：20/21b/21a/21c/22b/22c/27 提交并写 v1.1 |
| `a-stage3-ui-06-a-regression.png` | `28a` 输出：折扣 27、汇总 15、窗口 10，合计 52/0 |
| `a-stage3-ui-07-merge-verification.png` | `verify_stage3` 输出：28a 52 + 28b 8 + 28c 63 = 123/0 |
| `a-stage3-ui-08-isolation-26a.png` | 26a 双会话：脏读 RU/RC、不可重复读 RC/RR 的原始输出 |

## 复跑

先启动 SQL Server，确保 `KFC_DB` 为 v1.1，再运行：

```bash
./.venv/Scripts/python.exe -X utf8 result/stage3/a-stage3-ui/capture.py
```

脚本读取被忽略的 `.demo/demo_store_manager.txt` 取得演示账号，不把口令写进截图或仓库。
