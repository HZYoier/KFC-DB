# 成员 C 联调验收 · 2026-12-23

基线 c8bc3f3，SQL Server Express，Windows 认证。B 的模拟订单和演示库导出分别核对。前者从订单到入库全链复跑，后者只验证已交付文件与模型。本机 DB_ID('KFC_DEMO_V11') 为 NULL，无法回查 B 本机的原始 12 单。

## 首轮差异与原因

- [12 月 18 日回放](README.md)用两款商品的固定销量验证接口。A 当时的脚本丢失负原值、近整数多进一件、缺测试明细，三天样本失败后也没有运行记录。旧结果不能充当本次六款商品的预测成绩。
- C 的对账脚本默认读取 KFC_DB。B 把模拟订单和 Stage4DailySales 分放在两个库，预测库的业务种子订单不能用来核对模拟历史。
- 重建的 full、train、test 与仓库工作区相比各少 541、433、109 字节，分别对应表头和每行的 CR。统一换行后字节一致，未改动 B 的文件。

## 修正及复跑

C 增加 --database 指定结算视图所在库，默认行为不变。新增[联调测试](../../../tests/stage4/c_live_replay.py)核对两套日历、拆分、测试实际值及重建产物，并用两个独立连接在同一屏障后请求鸡腿肉收货。程序会提交采购和库存变更，仅用于全新实验库。两库名及输出目录须未占用，B 生成器会刷新同名历史库。以下命令从仓库根目录执行，每步检查退出码。

```powershell
$env:TEMP='D:\DBLab\_kfcdb_tmp'; $env:TMP=$env:TEMP; $env:PYTHONDONTWRITEBYTECODE='1'; $py='D:\Miniconda\envs\py_env3.11\python.exe'; $dir=Join-Path $env:TEMP ([guid]::NewGuid().ToString()); $db='KFC_B4_C23VERIFY'; $srv='.\SQLEXPRESS'
& $py -X utf8 -m unittest discover -s tests/stage4 -p test_train_predict.py
& $py -X utf8 tools/b_stage4_lab.py --server $srv --database $db
if($LASTEXITCODE){throw 'lab'}
& $py -X utf8 tools/build_week15_dataset.py --server $srv --database $db --catalog-db $db --output $dir
if($LASTEXITCODE){throw 'build'}
& $py -X utf8 tools/train_predict.py --server $srv --database $db --test-days 18 --write --out "$dir\b-model.json"
if($LASTEXITCODE){throw 'train'}
& $py -X utf8 result/stage4/c-product-inventory/check_dataset.py result/stage4/dataset/full.csv result/stage4/dataset/train.csv result/stage4/dataset/test.csv --database KFC_B4_C23VERIFY_HISTORY --start 2026-09-10 --holiday 2026-10-01
if($LASTEXITCODE){throw 'reconcile'}
& $py -X utf8 tests/stage4/c_live_replay.py $db $dir
```

A 的训练从 Stage4DailySales 读取，指定 18 天测试期。复跑演示库 CSV 时从 full.csv 首行读取 dataset_version，传给 train_predict.py 的 --dataset-version，使用 --csv、--test-days 18 和仓库外 --out，不写库。JSON 解析后与 b-settled/b-model.json 相同。

另取模拟 full.csv 表头及前 18 行构成三天样本，传 --csv、--write 和 --dataset-version c23-short。预期退出 1，库内只新增一次 FAILED，未新增商品结果。另一个全新 KFC_DB 按 [v1.2 验收顺序](../c-prediction/README.md)在 run_stage3 后先执行 30b_daily_sales，再执行 run_stage4 和 33，最后执行 c_prediction、c_restock 和 verify_stage3。

## 终轮结果

模拟历史为 6000 单、7737 条明细、381 单取消。90 天共 7745 件，38 个商品日为零。训练截止 11 月 20 日，测试从 11 月 21 日至 12 月 8 日，预测 12 月 9 日。按 B 日历仅 10 月 1 日标记节假日。模拟模型 JSON 与 B 归档逐字节一致。两份导出各核对 108 个测试实际值。

```text
products=6 rows=540 train=432 test=108 sold=7745 zero_rows=38
weekday: days=63 mean_units=77.683
weekend: days=26 mean_units=104.769
holiday: days=1 mean_units=127.000
RESULT: pass=3 fail=0
writeback run_id=1 status=SUCCESS failure_reason=None
b-settled rows 540 test actuals 108 units 24
dataset rows 540 test actuals 108 units 7745
race ['duplicate', 'ok'] received=2 skipped=4 duplicate=1
RESULT: pass=12 fail=0
writeback run_id=2 status=FAILED failure_reason=PredictionError: 历史日期不足，至少需要 6 天数据
RESULT: pass=1 fail=0
```

| 原料 | 需求 | 入库 | 现有量变化 |
| --- | ---: | ---: | --- |
| 鸡腿肉 | 50 片 | 50 片 | 40 → 90 |
| 薯条 | 2550 克 | 2550 克 | 1000 → 3550 |

两种汉堡和套餐合计 18 + 16 + 8 × 2 = 50 片。另四种原料库存足够，跳过入库。并发请求一笔成功，另一笔报 54608 并独立保留零入库失败反馈。已核对关闭的采购单、明细、收货流水、AuditLog 和 InventoryAudit。B 的追溯表使用 run_id 2，本次跳过演示库写回，成功批为 1，两库按数据版本和业务键对照。

模型角色通过临时无登录用户模拟。读取销量、修改销量、执行写回、执行收货四项权限分别为 1、0、1、0。结构摘要匹配 v1.3。A 单测 12/12，独立库商品映射 3/0、写回 9/0、补货 9/0、第三阶段 123/0，正常链退出码均为 0。已清理三个验证库。

## SHA-256（本机工作区）

```text
3F2D322CDACDE9A199D1967B1541B0ECB827419E1A73971DB8BA53401F9CA994  tests/stage4/c_live_replay.py
C14D3F903F7DB19DA628C6E1E6575A73447F11E5042A845E3484814AF34F5C4B  result/stage4/c-product-inventory/check_dataset.py
483BA26C16B6B68C3D9D88F794EEBF6088C50F82AC0FB4A73D6D03B9755DFFED  tools/train_predict.py
3149651C697AD48509E0FF3357B1F44C90F328EA6129583FD0E899D7F578155E  tools/build_week15_dataset.py
```
