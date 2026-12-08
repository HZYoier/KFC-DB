"""Run whole-project HTTP integration on the B runner's disposable formal v1.1."""
import argparse
from pathlib import Path
import runpy
from secrets import token_hex
import sys
from unittest.mock import patch
from uuid import uuid4

import pyodbc

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'tests/stage2/orders'))
from check_migration import as_user, check_web, run


def http_integration(conn, name, server):
    # The employee exercise uses actual temporary SQL logins and all HTTP writes.
    # Stock margin isolates this flow from earlier destructive boundary fixtures.
    run(conn, 'UPDATE dbo.Inventory SET on_hand_qty=locked_qty+100000;')
    mobile, product = run(conn, """SELECT TOP (1) c.mobile,p.product_id
        FROM dbo.Customer c CROSS JOIN dbo.Product p
        WHERE c.status='ACTIVE' AND p.status='ACTIVE' AND p.product_type='SINGLE'
          AND EXISTS(SELECT 1 FROM dbo.ProductBom b WHERE b.product_id=p.product_id)
        ORDER BY c.customer_id,p.product_id;""")[0][0]
    check_web(conn, server, name, mobile, product)
    run(conn, """UPDATE dbo.EmployeeAccount SET database_user_name=login_name
        WHERE login_name IN ('test_cashier','test_chef','test_packer','test_waiter','test_rider','test_store_manager');""")
    print('PASS formal v1.1 employee login, all order HTTP writes and two-rider claim')

    # Reuse C's real SQL-role HTTP checks with this isolated connection config.
    # Its original fixture has exactly two settled orders; this test has more.
    source = (ROOT / 'result/stage3/scripts/c-v11-app-smoke.py').read_text(encoding='utf-8-sig')
    source = source.replace('r".\\SQLEXPRESS", "KFC_DB"', repr(server) + ', ' + repr(name))
    source = source.replace("b.source_baseline='C-Stage3-Disposable'", "b.source_baseline='B-disposable-rehearsal'")
    source = source.replace('raw[0][0] == 2', 'raw[0][0] >= 2')
    assert 'C-Stage3-Disposable' not in source and 'r".\\SQLEXPRESS"' not in source
    smoke = {'__name__': 'integration_smoke'}
    exec(compile(source, 'C-v11-app-smoke-adapted-to-B-fixture', 'exec'), smoke)
    with patch.object(smoke['db'], 'open_connection', side_effect=smoke['connect_as_user']):
        manager = smoke['login']('test_store_manager')
        from app.master.routes import ENTITIES
        for entity in ENTITIES:
            response = manager.get('/api/master/' + entity)
            assert response.status_code == 200 and response.get_json()['code'] == ENTITIES[entity]['code']
        label = 'Joint-' + uuid4().hex[:20]
        token = manager.get('/api/csrf').get_json()['csrf_token']
        path = '/api/master/category/create'
        assert manager.post(path, json={'category_name': label}).status_code == 403
        response = manager.post(path, json={'category_name': label}, headers={'X-CSRF-Token': token})
        assert response.status_code == 200 and response.get_json()['ok']
        assert run(conn, 'SELECT COUNT(*) FROM dbo.Category WHERE category_name=?;', (label,))[0][0][0] == 1
        item = int(run(conn, 'SELECT MIN(ingredient_id) FROM dbo.Inventory;')[0][0][0])
        before = run(conn, 'SELECT on_hand_qty FROM dbo.Inventory WHERE ingredient_id=?;', (item,))[0][0][0]
        response = manager.post('/inventory/adjust', data={'ingredient_id': str(item), 'on_hand_delta': '1', 'reason': 'project joint test'})
        assert response.status_code == 302
        assert run(conn, 'SELECT on_hand_qty FROM dbo.Inventory WHERE ingredient_id=?;', (item,))[0][0][0] == before + 1
        cashier = smoke['login']('test_cashier')
        assert cashier.get('/api/master/category').status_code == 403
    print('PASS real SQL master lists (nine entities), API write and CSRF, inventory HTTP adjustment, cashier denial')

    from app import create_app
    from app.common.config import DbConfig
    app = create_app(DbConfig('ODBC Driver 18 for SQL Server', server, name, trust_server_certificate='yes'))
    login, password = 'KFC_B_GUEST_' + uuid4().hex, 'B!7a' + token_hex(20)
    created = False
    try:
        run(conn, f"CREATE LOGIN [{login}] WITH PASSWORD='{password}',CHECK_POLICY=ON;")
        created = True
        # cust_app is WITHOUT LOGIN. Use an independent user with its exact
        # object grants, so the source principal and shared provisioning stay intact.
        run(conn, f'CREATE USER [{login}] FOR LOGIN [{login}];')
        grants = run(conn, """SELECT permission_name,OBJECT_SCHEMA_NAME(major_id),OBJECT_NAME(major_id)
            FROM sys.database_permissions WHERE grantee_principal_id=USER_ID('cust_app')
              AND class=1 AND minor_id=0 AND state='G';""")[0]
        assert len(grants) == 5
        for permission, schema, object_name in grants:
            assert permission in ('SELECT', 'EXECUTE') and schema == 'dbo'
            assert object_name.replace('_', '').isalnum()
            run(conn, f'GRANT {permission} ON OBJECT::dbo.[{object_name}] TO [{login}];')
        with patch.dict('os.environ', KFC_CUST_DB_LOGIN=login, KFC_CUST_DB_PASSWORD=password):
            client = app.test_client()
            assert client.get('/customer').status_code == 200
            with client.session_transaction() as state:
                csrf = state['customer_csrf']
            mobile = '19' + str(int(uuid4().hex[:10], 16)).zfill(13)[-9:]
            catalog = client.post('/customer/register', data={'mobile': mobile, 'csrf': csrf}, follow_redirects=True)
            assert catalog.status_code == 200 and '香辣' in catalog.get_data(as_text=True)
            combo, child = run(conn, """SELECT TOP (1) cc.combo_product_id,cc.child_product_id
                FROM dbo.ComboComponent cc JOIN dbo.Product p ON p.product_id=cc.combo_product_id
                WHERE p.status='ACTIVE' ORDER BY cc.combo_product_id,cc.child_product_id;""")[0][0]
            shortage = client.post('/customer/order', data={'csrf': csrf, f'qty_{child}': '200000'})
            assert shortage.status_code == 409 and '门店可售库存不足' in shortage.get_data(as_text=True)
            response = client.post('/customer/order', data={
                'csrf': csrf, f'qty_{combo}': '1', f'qty_{child}': '2',
            }, follow_redirects=True)
            assert response.status_code == 200, response.get_data(as_text=True)
            assert response.request.path == '/customer/menu' and '下单成功' in response.get_data(as_text=True)
            order_id, number, code = run(conn, """SELECT TOP (1) o.order_id,o.order_no,o.pickup_code FROM dbo.SalesOrder o
                JOIN dbo.Customer c ON c.customer_id=o.customer_id WHERE c.mobile=? ORDER BY o.order_id DESC;""", (mobile,))[0][0]
            extra = run(conn, """SELECT item_role,quantity FROM dbo.SalesOrderItem
                WHERE order_id=? AND product_id=? ORDER BY item_role;""", (order_id, child))[0]
            assert [row[0] for row in extra] == ['COMPONENT', 'SELLABLE'] and extra[1][1] == 2
            latest = client.get('/customer/orders?latest=1')
            assert latest.status_code == 200
            assert all(value in latest.get_data(as_text=True) for value in (number, '当前状态', '待付款', '取消订单'))
            result = client.post('/customer/orders', data={'mobile': mobile, 'pickup': code, 'csrf': csrf})
            assert result.status_code == 200 and number in result.get_data(as_text=True)
            other = client.post('/customer/orders', data={'mobile': '18800000000', 'pickup': code, 'csrf': csrf})
            assert number not in other.get_data(as_text=True)
            credentials = {'mobile': mobile, 'pickup': code}
            assert client.post('/customer/orders/cancel', data=credentials).status_code == 403
            assert client.post('/customer/orders/cancel', data={
                **credentials, 'csrf': csrf, 'mobile': '18800000000',
            }).status_code == 404
            for _ in range(2):
                cancelled = client.post('/customer/orders/cancel', data={**credentials, 'csrf': csrf})
                assert cancelled.status_code == 200 and '已取消' in cancelled.get_data(as_text=True)
            movements = run(conn, """SELECT ingredient_id, SUM(locked_delta), COUNT(*)
                FROM dbo.InventoryMovement WHERE reference_type='ORDER' AND reference_id=?
                GROUP BY ingredient_id;""", (order_id,))[0]
            assert movements and all(balance == 0 and count == 2 for _, balance, count in movements)
            assert client.post('/customer/order', data={'csrf': csrf}).status_code == 400
            delivery = {'mobile': mobile, 'csrf': csrf, 'fulfillment': 'DELIVERY'}
            assert client.post('/customer/continue', data=delivery).status_code == 400
            address = '演示路 12 号'
            assert client.post('/customer/continue', data={
                **delivery, 'delivery_address': address,
            }).status_code == 303
            receipt = client.post('/customer/order', data={
                'csrf': csrf, f'qty_{child}': '1',
            }, follow_redirects=True)
            assert receipt.status_code == 200 and '下单成功' in receipt.get_data(as_text=True)
            delivery_id, delivery_no, total, pickup, stored_address = run(conn, """SELECT TOP (1)
                o.order_id, o.order_no, o.total_amount, o.pickup_code, o.delivery_address
                FROM dbo.SalesOrder o JOIN dbo.Customer c ON c.customer_id=o.customer_id
                WHERE c.mobile=? AND o.fulfillment_method='DELIVERY' ORDER BY o.order_id DESC;""", (mobile,))[0][0]
            assert stored_address == address and pickup is None
            query = {'mobile': mobile, 'pickup': delivery_no, 'csrf': csrf}
            def customer_sees(text):
                assert text in client.post('/customer/orders', data=query).get_data(as_text=True)
            customer_sees('待付款')
            with as_user(conn, 'test_cashier'):
                run(conn, "EXEC dbo.sp_pay_order ?, 'CASH', ?, NULL;", (delivery_id, total))
            with as_user(conn, 'test_chef'):
                run(conn, 'EXEC dbo.sp_start_production ?;', (delivery_id,))
            with as_user(conn, 'test_packer'):
                run(conn, 'EXEC dbo.sp_finish_production ?;', (delivery_id,))
            customer_sees('待配送')
            rider_id = run(conn, "SELECT employee_id FROM dbo.EmployeeAccount WHERE database_user_name='test_rider';")[0][0][0]
            with as_user(conn, 'test_rider'):
                assert delivery_id in [row[1] for row in run(conn, 'EXEC dbo.sp_list_deliveries_available_for_pickup;')[0]]
                run(conn, 'EXEC dbo.sp_pick_up_delivery ?, ?;', (delivery_id, rider_id))
                assigned = run(conn, 'EXEC dbo.sp_list_my_deliveries;')[0]
                assert any(row[1] == delivery_id and row[-1] == address for row in assigned)
            customer_sees('配送中')
            with as_user(conn, 'test_rider'):
                run(conn, 'EXEC dbo.sp_confirm_delivery ?;', (delivery_id,))
            customer_sees('已完成（已送达）')
        print('PASS customer delivery: address required, order tracked, assigned rider sees address and completes delivery')
        print('PASS real guest SQL login: combo and extra child, current status, verified cancel and inventory release')
    finally:
        if created:
            run(conn, f'DROP LOGIN [{login}];')
    print('RESULT: project HTTP integration groups=4 failed=0')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sql-server', required=True)
    args = parser.parse_args()
    module = runpy.run_path(str(Path(__file__).with_name('run_b_stage3.py')))
    entry = module['main']
    original = entry.__globals__['check_b']
    def check(conn, name, server):
        original(conn, name, server)
        http_integration(conn, name, server)
    entry.__globals__['check_b'] = check
    sys.argv = [sys.argv[0], '--sql-server', args.sql_server, '--verify-all', '--concurrency-v2', '--review-c']
    entry()


if __name__ == '__main__':
    main()
