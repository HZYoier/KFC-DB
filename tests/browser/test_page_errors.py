"""Browser/API response split and safe text. Run with unittest discover -s tests/browser."""
import unittest

from flask import Flask

from app.common.errors import AppError, register_error_handlers
from app.common.page_messages import page_message


class PageErrors(unittest.TestCase):
    def setUp(self):
        app = Flask("app")
        register_error_handlers(app)

        @app.get("/example")
        @app.get("/api/example")
        def unavailable():
            raise AppError("E_DB", raw_message="private-driver-detail")

        self.client = app.test_client()

    def test_browser_gets_safe_recovery_page(self):
        for path, status in [("/example", 503), ("/missing", 404)]:
            with self.subTest(path=path):
                result = self.client.get(path, headers={"Accept": "text/html"})
                self.assertEqual(result.status_code, status)
                self.assertEqual(result.mimetype, "text/html")
                self.assertIn(b'role="alert"', result.data)
                self.assertIn(b'href="/login"', result.data)
                self.assertNotIn(b"private-driver-detail", result.data)

    def test_api_and_json_clients_keep_the_contract(self):
        for path, accept in [("/api/example", "text/html"), ("/example", "application/json")]:
            result = self.client.get(path, headers={"Accept": accept})
            self.assertEqual(result.status_code, 503)
            self.assertEqual(set(result.json), {"code", "message", "request_id"})
            self.assertNotIn(b"private-driver-detail", result.data)

    def test_role_specific_hints(self):
        for number, hint in [(52202, "应付金额"), (52301, "开始制作"), (52401, "制作中"),
                             (52501, "待取餐"), (52602, "待配送"), (52701, "配送中"),
                             (54213, "折后明细"), (54308, "锁定量"), (1222, "超时"), (1205, "并发")]:
            with self.subTest(number=number):
                err = AppError("E_RULE", sql_number=number)
                self.assertIn(hint, page_message(err))

    def test_inventory_reason_is_never_echoed(self):
        for reason in ("采购单不存在", "可用库存不足", "未知原因"):
            err = AppError("E_RULE", sql_number=50000, raw_message=reason + " private-driver-detail")
            self.assertNotIn("private-driver-detail", page_message(err))
            self.assertNotIn("原因见提示", page_message(err))
