"""app.auth 顾客自助页面测试：不连库，替换 cust_app DAO。"""

from __future__ import annotations

import unittest
from unittest.mock import patch
from werkzeug.datastructures import MultiDict

from app import create_app
from app.auth import customer_service
from app.common.config import DbConfig
from app.common.errors import AppError


class CustomerServiceTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app(
            DbConfig(driver="ODBC Driver 18 for SQL Server", server="localhost", database="KFC_DB")
        )
        self.app.config.update(TESTING=True)
        self.client = self.app.test_client()
        self.session = patch(
            "app.auth.customer_service._session",
            return_value={"db_login": "cust_app", "db_password": "test-only"},
        )
        self.session_mock = self.session.start()
        self.addCleanup(self.session.stop)
        products = patch(
            "app.auth.customer_service.customer_dao.list_products",
            return_value=[{"product_id": 1, "product_name": "鸡腿堡", "effective_price": "12.50"}],
        )
        products.start()
        self.addCleanup(products.stop)
        self.client.get("/customer")

    def post(self, path, data, **kwargs):
        with self.client.session_transaction() as state:
            csrf = state["customer_csrf"]
        payload = MultiDict(data)
        payload.add("csrf", csrf)
        return self.client.post(path, data=payload, **kwargs)

    def enter(self):
        return self.post("/customer/continue", {"mobile": "13800138000"}, follow_redirects=True)

    def test_01_home_is_public_and_menu_has_separate_route(self):
        response = self.client.get("/customer")
        self.assertEqual(response.status_code, 200)
        body = response.get_data(as_text=True)
        self.assertIn("顾客自助", body)
        self.assertIn("注册顾客", body)
        self.assertIn("查我的订单", body)
        self.assertIn("/customer/register", body)
        self.assertIn("/customer/continue", body)
        self.assertIn("/customer/orders", body)
        self.assertEqual(self.client.get("/customer/menu").status_code, 302)
        self.assertIn("鸡腿堡", self.enter().get_data(as_text=True))

    def test_02_register_rejects_bad_mobile_without_dao(self):
        with patch("app.auth.customer_service.customer_dao.register") as dao:
            self.assertEqual(self.client.post("/customer/register").status_code, 403)
            response = self.post("/customer/register", {"mobile": "123"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("请检查输入内容", response.get_data(as_text=True))
        dao.assert_not_called()

    def test_03_register_success_opens_menu_and_passes_mobile(self):
        with patch(
            "app.auth.customer_service.customer_dao.register",
            return_value=[{"customer_id": 7, "member_level_id": 1, "is_new": 1}],
        ) as dao:
            response = self.post("/customer/register", {"mobile": "13800138000"}, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        body = response.get_data(as_text=True)
        self.assertEqual(response.request.path, "/customer/menu")
        self.assertIn("鸡腿堡", body)
        dao.assert_called_once()
        self.assertEqual(dao.call_args.args[1], "13800138000")

    def test_04_place_order_rejects_bad_items_without_dao(self):
        self.enter()
        with patch("app.auth.customer_service.customer_dao.place_order") as dao:
            response = self.post("/customer/order", {"qty_1": "1\n3 2"})
        self.assertEqual(response.status_code, 400)
        dao.assert_not_called()

    def test_13_stock_shortage_explains_retry_and_preserves_quantities(self):
        self.enter()
        error = AppError("E_RULE", sql_number=50000,
                         raw_message="sp_lock_order_inventory：可用库存不足，拒绝锁库并回滚订单创建。")
        with patch.object(customer_service, "place_order", side_effect=error):
            response = self.post("/customer/order", {"qty_1": "5"})
        body = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 409)
        self.assertIn("门店可售库存不足，请减少商品份数或换选其他商品后再提交。", body)
        self.assertIn('value="5"', body)
        self.assertNotIn("sp_lock_order_inventory", body)

    def test_05_place_order_normalizes_line_items_and_renders_result(self):
        self.enter()
        with patch(
            "app.auth.customer_service.customer_dao.place_order",
            return_value=[{
                "order_id": 9,
                "order_no": "ORDER-9",
                "pickup_code": "ABCDEF0123456789ABCD",
                "total_amount": "12.50",
                "order_status": "PENDING_PAYMENT",
            }],
        ) as dao:
            response = self.post("/customer/order", {"qty_1": "2", "qty_3": "1"})
            self.assertEqual(response.status_code, 303)
            self.assertEqual(response.location, "/customer/menu")
            body = self.client.get(response.location).get_data(as_text=True)
            self.client.get(response.location)
        self.assertIn("ORDER-9", body)
        self.assertIn("ABCDEF0123456789ABCD", body)
        self.assertIn("鸡腿堡", body)
        self.assertIn("/customer/orders?latest=1", body)
        dao.assert_called_once()
        self.assertEqual(
            dao.call_args.args[2],
            '[{"product_id":1,"quantity":2},{"product_id":3,"quantity":1}]',
        )
        switched = self.post("/customer/continue", {"mobile": "13900139000"}, follow_redirects=True)
        self.assertNotIn("ORDER-9", switched.get_data(as_text=True))

    def test_06_place_order_rejects_duplicate_product(self):
        self.enter()
        with patch("app.auth.customer_service.customer_dao.place_order") as dao:
            response = self.post("/customer/order", [("qty_1", "2"), ("qty_1", "3")])
        self.assertEqual(response.status_code, 400)
        dao.assert_not_called()

    def test_07_list_orders_rejects_bad_pickup(self):
        with patch("app.auth.customer_service.customer_dao.list_orders") as dao:
            response = self.post(
                "/customer/orders",
                data={"mobile": "13800138000", "pickup": "XYZ"},
            )
        self.assertEqual(response.status_code, 400)
        dao.assert_not_called()

    def test_08_list_orders_uppercases_pickup_and_renders_rows(self):
        with patch(
            "app.auth.customer_service.customer_dao.list_orders",
            return_value=[{
                "order_id": 9,
                "order_no": "ORDER-9",
                "order_status": "PENDING_PAYMENT",
                "fulfillment_method": "PICKUP",
                "total_amount": "12.50",
                "ordered_at": "2026-11-09 12:00:00",
                "pickup_code": "ABCDEF0123456789ABCD",
            }],
        ) as dao:
            response = self.post(
                "/customer/orders",
                data={"mobile": "13800138000", "pickup": "abcdef0123456789abcd"},
            )
        self.assertEqual(response.status_code, 200)
        self.assertIn("ORDER-9", response.get_data(as_text=True))
        dao.assert_called_once()
        self.assertEqual(dao.call_args.args[2], "ABCDEF0123456789ABCD")

    def test_09_missing_cust_credentials_is_503_and_does_not_call_dao(self):
        self.session_mock.side_effect = AppError("E_DB")
        with patch("app.auth.customer_service.customer_dao.register") as dao:
            response = self.post("/customer/register", {"mobile": "13800138000"})
        self.assertEqual(response.status_code, 503)
        self.assertIn("系统暂时无法完成操作", response.get_data(as_text=True))
        dao.assert_not_called()

    def test_10_dao_binds_customer_place_order_contract_types(self):
        with patch("app.auth.customer_dao.execute_procedure", return_value=[]) as execute:
            customer_service.place_order("13800138000", "1 2")
        execute.assert_called_once()
        name = execute.call_args.args[1]
        params = execute.call_args.args[2]
        self.assertEqual(name, "sp_customer_place_order")
        self.assertEqual(
            [param.value for param in params],
            ["13800138000", '[{"product_id":1,"quantity":2}]', "PICKUP", None, None, None],
        )

    def test_11_recent_orders_show_three_newest_first_for_the_same_phone(self):
        self.enter()
        orders = [
            {
                "order_id": number, "order_no": f"HISTORY-{number}",
                "pickup_code": f"{number:020X}", "total_amount": "12.50",
                "order_status": "PENDING_PAYMENT",
            }
            for number in (101, 102, 103)
        ]
        by_code = {order["pickup_code"]: order for order in orders}
        with patch.object(customer_service, "place_order", side_effect=[[order] for order in orders]):
            for _ in orders:
                self.assertEqual(self.post("/customer/order", {"qty_1": "1"}).status_code, 303)

        orders[1]["order_status"] = "IN_PRODUCTION"
        with patch.object(customer_service, "list_orders",
                          side_effect=lambda mobile, code: [by_code[code]]) as dao:
            response = self.post("/customer/orders", {"mobile": "13800138000"})
            body = response.get_data(as_text=True)
            self.assertEqual(response.status_code, 200)
            self.assertIn("最近订单（3 笔）", body)
            self.assertIn("制作中", body)
            self.assertLess(body.index("HISTORY-103"), body.index("HISTORY-102"))
            self.assertLess(body.index("HISTORY-102"), body.index("HISTORY-101"))
            self.assertEqual(dao.call_count, 3)
            dao.reset_mock()

            other = self.post("/customer/orders", {"mobile": "13900139000"})
            self.assertNotIn("HISTORY-", other.get_data(as_text=True))
            dao.assert_not_called()

    def test_12_fresh_browser_requires_pickup_code_to_recover_an_order(self):
        mobile = "13800138000"
        pickup = "ABCDEF0123456789ABCD"
        order = {"order_id": 15, "order_no": "RECOVER-15", "pickup_code": pickup,
                 "order_status": "PAID", "total_amount": "12.50"}
        with patch.object(customer_service, "list_orders", return_value=[order]) as dao:
            body = self.post("/customer/orders", {"mobile": mobile}).get_data(as_text=True)
            self.assertNotIn("RECOVER-15", body)
            dao.assert_not_called()
            self.assertIn("RECOVER-15", self.post("/customer/orders", {
                "mobile": mobile, "pickup": pickup.lower(),
            }).get_data(as_text=True))
            self.assertIn("RECOVER-15", self.post("/customer/orders", {
                "mobile": mobile,
            }).get_data(as_text=True))
            self.assertEqual(dao.call_count, 2)


if __name__ == "__main__":
    unittest.main()
