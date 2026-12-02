# 成员 C 第三阶段截图

图 1 至图 4 来自 2026 年 12 月 2 日的一次性正式 v1.1 库。`capture.py` 通过 Flask 测试客户端执行路由，以 Windows 集成连接及 `EXECUTE AS USER` 使用阶段一的测试店长和值班经理。Edge 无界面模式渲染实际 HTML。运行不需要演示口令。

| 文件 | 可核对结果 |
| --- | --- |
| `c-stage3-ui-01-adjustment.png` | 店长调整后，原料 #10 现有量 112.500 kg、锁定量 0，流水有调整 +2.500 和收货 +4.000、+6.000 |
| `c-stage3-ui-02-audit.png` | 该原料的四条审计记录，最后一条显示店长将 110.000 调到 112.500 |
| `c-stage3-ui-03-replenishment.png` | 值班经理取得 7.500 kg 建议量，已关闭采购单的已收与订购均为 10.000 kg |
| `c-stage3-ui-04-audit-denied.png` | 值班经理直接访问原料审计，实际响应 HTTP 403 |
| `c-stage3-ui-05-validation.png` | 实测终端摘录，正式权限 64/78、C 域 63/0、合并 123/0、25c 提交 18/0 |
| `c-stage3-ui-06-deadlock.png` | 11 月 25 日原始并发输出节选，反向与同序各取第一轮，末行是原实验 12/0 |

图 5 与图 6 用等宽排版呈现实测终端输出，页面图和摘录均可对照原始记录。 [12 月 2 日取证输出](../c-report-verification-2026-12-02.txt) · [11 月 25 日并发原始证据](../c-business-concurrency-2026-11-25.txt)

## 复跑

1. 在干净的一次性 `KFC_DB` 上按证据索引部署正式 v1.1，采集基线时使用 `SourceBaseline=C-Stage3-Disposable`。 [部署顺序](../README.md)
2. 从仓库根目录运行下列命令。第二个 SQL 入口会提交一笔测试采购，截图脚本会再提交一次店长库存调整，最后清理一次性库。每次复跑的原料 ID 和单号可能不同。

```powershell
$sqlcmd = 'C:\Program Files\Microsoft SQL Server\Client SDK\ODBC\180\Tools\Binn\sqlcmd.exe'
$python = 'D:\Miniconda\envs\py_env3.11\python.exe'
$verify = 'D:\DBLab\_kfcdb_tmp\c-report-verify.txt'
$receipt = 'D:\DBLab\_kfcdb_tmp\c-report-25c.txt'

& $sqlcmd -S '.\SQLEXPRESS' -E -C -f 65001 -b -I -i 'D:\DBLab\KFC-DB\sql\stage3\verify_stage3.sql' -o $verify
if ($LASTEXITCODE) { throw 'verify_stage3 failed' }
& $sqlcmd -S '.\SQLEXPRESS' -E -C -f 65001 -b -I -d KFC_DB -v Mode=commit -i 'D:\DBLab\KFC-DB\sql\stage3\25c_tx_replenishment_receipt.sql' -o $receipt
if ($LASTEXITCODE) { throw '25c failed' }
& $python -X utf8 result/stage3/c-stage3-ui/capture.py --verify-log $verify --receipt-log $receipt
```

## SHA-256

```text
0a500a19984c8ee70189c9034c3ca72ba4f8efab86027e968f78ee62033f5db9  c-stage3-ui-01-adjustment.png
ad405333e474a49c6bbc53c940548a00858f839f18f0308da13937c6efbfe3ed  c-stage3-ui-02-audit.png
64790d8978c8e303ff67443771fa24a250e853de2914f32f4ec8827579b30e2a  c-stage3-ui-03-replenishment.png
64a1f7a4027621c192a2b729843cbab5960464c2e14cf3246fb406a4bf068a1f  c-stage3-ui-04-audit-denied.png
d1dbd21e532db3fcdaedc413ef0c9e3ef4d6c875a62059435e591cbd088aba11  c-stage3-ui-05-validation.png
feb9a4674614dabbd28c3886a208ea4f9d97db6e791330acc22e0e204663f5a0  c-stage3-ui-06-deadlock.png
```
