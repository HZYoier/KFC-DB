# Local teaching machine only. Reuses the existing demo SQL logins, never copies passwords.
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
$target = 'KFC_B4_SHOWROOM'
$server = 'localhost\MSSQLSERVER2'
$out = Join-Path $env:TEMP ("kfc-showroom-" + [guid]::NewGuid())
& .venv/Scripts/python.exe -X utf8 tools/b_stage4_check.py --server $server --database $target --history-db KFC_SHOWROOM_HISTORY --dashboard --output $out
if ($LASTEXITCODE) { throw 'Showroom replay failed. Existing labs are not replaced.' }
$sql = "SET XACT_ABORT ON; BEGIN TRAN;"
foreach($role in 'cashier','chef','packer','waiter','rider','store_manager','shift_manager') {
    $sql += "CREATE USER kfc_demo_$role FOR LOGIN kfc_demo_$role;
             ALTER ROLE role_$role ADD MEMBER kfc_demo_$role;
             UPDATE EmployeeAccount SET database_user_name='kfc_demo_$role' WHERE database_user_name='test_$role';"
}
$sql += "CREATE USER kfc_demo_guest FOR LOGIN kfc_demo_guest;"
foreach($action in 'cancel_order','list_orders','place_order','register','list_products') {
    $sql += "GRANT EXECUTE ON dbo.sp_customer_$action TO kfc_demo_guest;"
}
sqlcmd -S $server -E -C -d $target -b -Q "$sql COMMIT"
if ($LASTEXITCODE) { throw 'Demo mapping failed.' }
