"""Capture the live customer flow in Edge against a disposable v1.1 database."""

from argparse import ArgumentParser
from base64 import b64decode
from contextlib import closing
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic, sleep
from unittest.mock import patch
from urllib.request import Request, urlopen

import pyodbc
from websocket import create_connection
from werkzeug.serving import make_server

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]))

from app import create_app
from app.common import db
from app.common.config import DbConfig

MOBILE = "00000012003"


def wait_for(check, description):
    deadline = monotonic() + 15
    while monotonic() < deadline:
        value = check()
        if value:
            return value
        sleep(0.1)
    raise RuntimeError(f"Timed out waiting for {description}")


def capture(ws, url, product_id):
    message_id = 0

    def call(method, **params):
        nonlocal message_id
        message_id += 1
        ws.send(json.dumps({"id": message_id, "method": method, "params": params}))
        while (message := json.loads(ws.recv())).get("id") != message_id:
            pass
        if "error" in message:
            raise RuntimeError(message["error"])
        return message["result"]

    def evaluate(expression):
        result = call("Runtime.evaluate", expression=expression, returnByValue=True)
        if "exceptionDetails" in result:
            raise RuntimeError(f"Browser action failed: {expression}")
        return result["result"].get("value")

    def wait_text(selector, text):
        wait_for(lambda: evaluate(
            f"document.querySelector({json.dumps(selector)})?.textContent.includes({json.dumps(text)})"
        ), text)

    def click(selector):
        evaluate(f"document.querySelector({json.dumps(selector)}).click()")

    def screenshot(name, height):
        call("Emulation.setDeviceMetricsOverride", width=1080, height=height,
             deviceScaleFactor=1, mobile=False)
        evaluate("window.scrollTo(0, 0)")
        data = b64decode(call("Page.captureScreenshot", format="png")["data"])
        assert data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) > 5000
        pages[f"c-stage3-ui-{name}.png"] = data

    pages = {}
    call("Page.navigate", url=f"{url}/customer")
    wait_text("h1", "开始点餐")
    wait_for(lambda: evaluate('document.readyState === "complete"'), "customer styles")
    screenshot("07-customer-entry", 440)
    evaluate(f"document.querySelector('#mobile').value = '{MOBILE}'")
    click("button.secondary[type=submit]")

    wait_text("#cart-summary", "请选择商品")
    add = f".quantity:has(input[name='qty_{product_id}']) button[data-change='1']"
    click(add)
    wait_text("#cart-summary", "已选 1 份 · 参考金额")
    screenshot("08-customer-menu", 620)
    click(".checkout button")

    wait_text(".receipt h2", "下单成功")
    number = evaluate("document.querySelector('.receipt dd').textContent")
    screenshot("09-customer-receipt", 845)
    click("nav a[href='/customer/orders']")

    wait_text("h2.lookup-heading", "最近订单（1 笔）")
    wait_text(".result", number)
    wait_text(".order-status", "待付款")
    screenshot("10-customer-recent-orders", 810)
    click(".cancel-order")

    wait_text(".order-status", "已取消")
    wait_text(".result", number)
    assert evaluate("document.querySelector('.cancel-order') === null")
    screenshot("11-customer-cancelled", 770)
    return pages, number


def run_browser(edge, scratch, url, product_id):
    with TemporaryDirectory(prefix="c-customer-edge-", dir=scratch, ignore_cleanup_errors=True) as tmp:
        profile = Path(tmp).resolve()
        assert profile.parent == scratch
        port_file = profile / "DevToolsActivePort"
        browser = subprocess.Popen([
            str(edge), "--headless=new", "--disable-gpu", "--no-first-run", "--hide-scrollbars",
            "--disable-background-networking", "--remote-debugging-port=0",
            f"--user-data-dir={profile}", "about:blank",
        ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            wait_for(port_file.is_file, "Edge debugging port")
            port = int(port_file.read_text(encoding="utf-8").splitlines()[0])
            with urlopen(Request(f"http://127.0.0.1:{port}/json/new?about:blank", method="PUT"), timeout=5) as response:
                target = json.load(response)
            with closing(create_connection(target["webSocketDebuggerUrl"], suppress_origin=True, timeout=10)) as ws:
                return capture(ws, url, product_id)
        finally:
            browser.terminate()
            browser.wait(timeout=10)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--server", default=r".\SQLEXPRESS")
    parser.add_argument("--scratch", type=Path, default=Path(r"D:\DBLab\_kfcdb_tmp"))
    parser.add_argument("--edge", type=Path,
                        default=Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"))
    args = parser.parse_args()
    if not __debug__ or not args.edge.is_file() or not args.scratch.is_dir():
        parser.error("Run with assertions enabled, an Edge executable and an existing scratch directory")

    pyodbc.pooling = False
    config = DbConfig("ODBC Driver 18 for SQL Server", args.server, "KFC_DB",
                      trust_server_certificate="yes", trusted_connection=True)
    original_connect = db.open_connection

    def connect_as_guest(session, **kwargs):
        assert session["db_login"] == "capture-guest"
        conn = original_connect(None, **kwargs)
        try:
            conn.execute("EXECUTE AS USER=N'cust_app';").close()
        except pyodbc.Error:
            conn.close()
            raise
        return conn

    with closing(original_connect(config=config)) as conn:
        assert conn.execute("""SELECT COUNT(*) FROM dbo.SchemaVersion AS v
            JOIN dbo.MigrationBatch AS b ON b.batch_id=v.batch_id
            WHERE v.version_code='v1.1' AND b.source_baseline='C-Stage3-Disposable';""").fetchval() == 1
        assert conn.execute("SELECT COUNT(*) FROM dbo.Customer WHERE mobile=?;", MOBILE).fetchval() == 0
        product_id = conn.execute("""SELECT TOP (1) cc.combo_product_id FROM dbo.ComboComponent AS cc
            JOIN dbo.Product AS p ON p.product_id=cc.combo_product_id WHERE p.status='ACTIVE'
            ORDER BY cc.combo_product_id;""").fetchval()

        app = create_app(config)
        with make_server("127.0.0.1", 0, app) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            with patch.object(db, "open_connection", side_effect=connect_as_guest), patch.dict(
                "os.environ", KFC_CUST_DB_LOGIN="capture-guest", KFC_CUST_DB_PASSWORD="capture-only",
            ):
                thread.start()
                try:
                    pages, number = run_browser(args.edge, args.scratch.resolve(),
                                                f"http://127.0.0.1:{server.server_port}", product_id)
                finally:
                    server.shutdown()
                    thread.join()

        order_id, status = conn.execute("SELECT order_id,order_status FROM dbo.SalesOrder WHERE order_no=?;",
                                        number).fetchone()
        assert status == "CANCELLED"
        movements = conn.execute("""SELECT ingredient_id,SUM(locked_delta),COUNT(*)
            FROM dbo.InventoryMovement WHERE reference_type='ORDER' AND reference_id=?
            GROUP BY ingredient_id;""", order_id).fetchall()
        assert movements and all(balance == 0 and count == 2 for _, balance, count in movements)
    for name, data in pages.items():
        (HERE / name).write_bytes(data)
    print(f"PASS Edge entry, cart JavaScript, receipt, recent orders and cancel for {number}")
    print(f"PASS SQL order status={status}; inventory lock released for {len(movements)} ingredients")
    print(f"RESULT: customer browser screenshots={len(pages)} fail=0")


if __name__ == "__main__":
    main()
