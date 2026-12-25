"""Open local Edge windows with independent employee sessions. Use only with our own local server."""

import json
import sys
from pathlib import Path

from playwright.sync_api import Error, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
ROUTES = {
    "cashier": "/orders/",
    "chef": "/orders/",
    "packer": "/orders/",
    "waiter": "/orders/",
    "rider": "/orders/",
    "shift_manager": "/inventory/",
    "store_manager": "/reports/forecast",
}


def open_roles(browser, base, accounts):
    pages = {}
    for role, path in ROUTES.items():
        page = browser.new_page(no_viewport=True)
        page.set_default_timeout(12000)
        page.goto(base + "/login")
        for key in ("login", "password"):
            page.fill("[name=" + key + "]", accounts[role][key])
        page.click("button[type=submit]")
        if page.url != base + "/":
            raise RuntimeError(f"{role} 登录失败，请核对本机演示账号")
        response = page.goto(base + path)
        if response.status != 200 or page.url != base + path:
            raise RuntimeError(f"{role} 页面不可用")
        pages[role] = page
    pages["customer"] = browser.new_page(no_viewport=True)
    pages["customer"].goto(base + "/customer")
    return pages


if __name__ == "__main__":
    accounts = json.loads(
        (ROOT / ".demo/demo-v11-accounts.json").read_text(encoding="utf-8-sig")
    )
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge", headless=False)
        pages = open_roles(
            browser, "http://127.0.0.1:" + str(int(sys.argv[1])), accounts
        )
        if "--check" in sys.argv:
            assert len(browser.contexts) == 8
            assert pages["store_manager"].locator("circle").count() == 90
            print("PASS: 8 independent Edge contexts, manager dashboard and 90 daily points")
            browser.close()
            sys.exit(0)
        print("角色已就绪。关闭所有演示窗口后服务退出。")
        while browser.is_connected() and any(not p.is_closed() for p in pages.values()):
            try:
                next(p for p in pages.values() if not p.is_closed()).wait_for_timeout(
                    900
                )
            except (StopIteration, Error):
                continue
