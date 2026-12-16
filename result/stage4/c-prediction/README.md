# 第 16 周写回验证 · 2026-12-16

SQL Server Express，基线 35cf5b2，成员 C。见[接口与计算样例](../../../docs/stage4/c-prediction-writeback.md)。验证使用真实商品、套餐、配方和库存种子。预测值来自测试输入，不代表模型效果。

## 首轮差异

初版部署通过，写回 8/0。复查发现视图按日期选整批，与计划 §6 按商品取最新值有差异。新批只含商品 1 时，商品 5 的旧有效结果也会消失。原 8 项没有覆盖这个场景。

## 修正与复跑

将最新成功判断限定在同商品、同预测日，增加局部重跑断言。按创建时间确认并清除本次测试库，从空实例重跑。以下命令在仓库根目录使用，须确认 KFC_DB 不存在。测试注入临时触发器并提交样例，只用于一次性库，结束后清理该库。

```powershell
function Invoke-KfcSql([string]$file, [string[]]$options) {
    & 'C:\Program Files\Microsoft SQL Server\Client SDK\ODBC\180\Tools\Binn\sqlcmd.exe' -S '.\SQLEXPRESS' -E -C -f 65001 -b -I -i (Resolve-Path $file).Path @options
    if ($LASTEXITCODE) { throw $file }
}
Invoke-KfcSql 'sql/stage1/run_all.sql'
Invoke-KfcSql 'sql/stage2/capture_baseline.sql' @('-v','SourceBaseline=C_week16','ConfirmAppStopped=YES')
Invoke-KfcSql 'sql/stage2/run_migration.sql'
Invoke-KfcSql 'sql/stage3/run_stage3.sql'
Invoke-KfcSql 'sql/stage4/run_stage4.sql'
Invoke-KfcSql 'tests/stage4/c_prediction.sql' @('-d','KFC_DB','-W')
Invoke-KfcSql 'sql/stage3/verify_stage3.sql'
```

## 终轮输出摘录

各入口退出码 0。v1.2 摘要与现库一致，Permission 64、RolePermission 78。第 6 次运行在写建议后主动抛错，断言三张明细表都未残留该批数据。清理后 DB_ID 为 NULL。

```text
RESULT: pass=1 fail=0 (v1.2)
1 SUCCESS NULL
2 SUCCESS NULL
3 FAILED insufficient samples
4 FAILED Incomplete or duplicate product results.
5 FAILED Invalid training window.
6 FAILED Injected suggestion failure.
7 SUCCESS NULL
RESULT: pass=9 fail=0
RESULT: stage3-regression suites=10 pass=123 fail=0 (28a 52 + 28b 8 + 28c 63)
```

## 脚本 SHA-256（CRLF）

```text
6752FA2623FC3543CB28E5A21EFB578889FC77C0DAE9E0A17EC60008D752640C  sql/stage4/31_prediction_schema.sql
3C7587DE0E62E92634AF553A65BA3C5E1644439DE58DE0337B54853C827E043B  sql/stage4/32_prediction_writeback.sql
B6B75B1A0E7777FD6A89FA2D24751B46A957417F694F75239FBFA62959353A7F  sql/stage4/run_stage4.sql
77B4D7378AEBDF4BD345D14FFF1F8809EEB0D4708B7158B0401DC0B3622A1E37  tests/stage4/c_prediction.sql
```
