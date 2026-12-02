"""Capture C's v1.1 inventory and verification evidence in Edge headless."""

from argparse import ArgumentParser
from contextlib import closing
from decimal import Decimal
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import subprocess
import sys

import pyodbc

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests/stage2/orders"))

from app import create_app
from app.common import db
from app.common.config import DbConfig
from check_migration import run


def capture_pages(config):
    pyodbc.pooling = False
    app = create_app(config)
    original_connect = db.open_connection
    manager_name, shift_name = "test_store_manager", "test_shift_manager"

    def connect_as(session, **kwargs):
        account = session["db_login"]
        assert account in (manager_name, shift_name)
        conn = original_connect(None, **kwargs)
        try:
            run(conn, f"EXECUTE AS USER=N'{account}';")
        except pyodbc.Error:
            conn.close()
            raise
        return conn

    def login(account):
        client = app.test_client()
        response = client.post("/login", data={"login": account, "password": "capture-only"})
        assert response.status_code == 302
        return client

    def response_page(response, status, *markers):
        html = response.get_data(as_text=True)
        assert response.status_code == status and all(marker in html for marker in markers)
        assert "capture-only" not in html
        return html

    with closing(pyodbc.connect(config.connection_string(), autocommit=True, timeout=5)) as conn:
        assert run(conn, """SELECT COUNT(*) FROM dbo.SchemaVersion AS v
            JOIN dbo.MigrationBatch AS b ON b.batch_id=v.batch_id
            WHERE v.version_code='v1.1' AND b.source_baseline='C-Stage3-Disposable';""")[0][0][0] == 1
        permissions = tuple(run(conn, """SELECT (SELECT COUNT(*) FROM dbo.Permission),
            (SELECT COUNT(*) FROM dbo.RolePermission);""")[0][0])
        assert permissions == (64, 78)
        item, name, po, status, received = run(conn, """SELECT TOP (1)
            ingredient_id, ingredient_name, purchase_order_no, purchase_status, received_qty
            FROM dbo.v_replenishment_dashboard
            WHERE ingredient_name LIKE N'C25-%' AND purchase_status='CLOSED'
            ORDER BY replenishment_suggestion_id DESC;""")[0][0]
        assert (status, received) == ("CLOSED", Decimal("10.000"))

        def stock():
            return tuple(run(conn, "SELECT on_hand_qty,locked_qty FROM dbo.Inventory WHERE ingredient_id=?;",
                             (item,))[0][0])

        assert stock() == (Decimal("110.000"), Decimal("0.000")), "Run 25c commit on a fresh lab"
        pages = {}
        with patch.object(db, "open_connection", side_effect=connect_as):
            manager = login(manager_name)
            adjust = manager.post("/inventory/adjust", data={
                "ingredient_id": item, "on_hand_delta": "2.500", "reason": "stage3 report fixture",
            })
            assert adjust.status_code == 302
            assert stock() == (Decimal("112.500"), Decimal("0.000"))
            overview = manager.get(f"/inventory/?ingredient_id={item}&ok=1")
            pages["01-adjustment"] = (response_page(overview, 200, name, "112.500", "ADJUSTMENT"), 1340, 1100)
            audit = manager.get(f"/inventory/audit?ingredient_id={item}")
            pages["02-audit"] = (response_page(audit, 200, manager_name, "110.000 → 112.500", "2.500"), 1260, 425)

            shift = login(shift_name)
            url = f"/inventory/replenishment/default?ingredient_id={item}&target_qty=120"
            suggestion = shift.get(url)
            pages["03-replenishment"] = (
                response_page(suggestion, 200, "数据库建议量：7.500", "CLOSED", po, "value=\"7.500\""), 1340, 1360,
            )
            forbidden = shift.get(f"/inventory/audit?ingredient_id={item}")
            pages["04-audit-denied"] = (response_page(forbidden, 403, "当前账号无权执行该操作"), 1100, 390)
            assert "112.500" not in pages["04-audit-denied"][0]

        print(f"PASS real Flask adjustment ingredient={item} on_hand=110.000 -> 112.500 locked=0.000")
        print(f"PASS real Flask replenishment target=120.000 suggested=7.500 purchase={po} received=10.000 status=CLOSED")
        print("PASS audit HTTP 200 as manager and HTTP 403 as shift manager")
        return pages, permissions


def terminal(title, source, lines):
    return f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<style>body{{margin:24px;background:#f6f8fa;color:#1f2328;font:16px 'Microsoft YaHei',sans-serif}}
h1{{font-size:23px;margin:0 0 8px}} small{{color:#57606a}}
pre{{background:white;padding:18px;border:1px solid #d0d7de;border-radius:8px;
font:15px/1.6 Consolas,'Microsoft YaHei',monospace;white-space:pre-wrap;overflow-wrap:anywhere}}</style>
</head><body><h1>{escape(title)}</h1><small>{escape(source)}</small>
<pre>{escape(chr(10).join(lines))}</pre></body></html>"""


def result_lines(path):
    return [line for line in path.read_text(encoding="utf-8-sig").splitlines() if line.startswith("RESULT:")]


def render(edge, scratch, name, page):
    html, width, height = page
    source = scratch / f"{name}.html"
    png = scratch / f"{name}.png"
    source.write_text(html, encoding="utf-8")
    subprocess.run([
        str(edge), "--headless=new", "--disable-gpu", "--no-first-run", "--hide-scrollbars",
        "--disable-background-networking", "--force-device-scale-factor=1",
        f"--user-data-dir={scratch / 'edge-profile'}", f"--window-size={width},{height}",
        f"--screenshot={png}", source.as_uri(),
    ], check=True, timeout=55, capture_output=True)
    data = png.read_bytes()
    assert data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) > 5000, name
    return data


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--verify-log", type=Path, required=True)
    parser.add_argument("--receipt-log", type=Path, required=True)
    parser.add_argument("--server", default=r".\SQLEXPRESS")
    parser.add_argument("--scratch", type=Path, default=Path(r"D:\DBLab\_kfcdb_tmp"))
    parser.add_argument("--edge", type=Path,
                        default=Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"))
    options = parser.parse_args()
    if not __debug__:
        parser.error("Run without Python optimization to enforce capture assertions")
    if not options.edge.is_file():
        parser.error("Edge executable not found")
    if not options.scratch.is_dir():
        parser.error("Scratch directory not found")

    verify = result_lines(options.verify_log)
    receipt = result_lines(options.receipt_log)
    assert any("pass=123 fail=0" in line for line in verify)
    assert any("mode=commit pass=18 fail=0" in line for line in receipt)
    pages, permissions = capture_pages(DbConfig(
        "ODBC Driver 18 for SQL Server", options.server, "KFC_DB",
        trust_server_certificate="yes", trusted_connection=True,
    ))
    verify_lines = [line for line in verify if line.startswith((
        "RESULT: c-programmability", "RESULT: c-triggers", "RESULT: c-transaction", "RESULT: stage3-",
    )) and "files=" not in line]
    pages["05-validation"] = (terminal("C 域与三域验收", "2026-12-02 实测终端输出摘录", [
        f"Permission / RolePermission: {permissions[0]} / {permissions[1]}", *verify_lines, *receipt,
    ]), 1260, 480)

    raw = (HERE.parent / "c-business-concurrency-2026-11-25.txt").read_text(encoding="utf-8").splitlines()
    start = next(i for i, line in enumerate(raw) if line.startswith("reverse P/Q"))
    end = next(i for i in range(start, len(raw)) if raw[i].startswith("order commits"))
    concurrency = raw[start:end] + [""] + [line for line in raw if line.startswith("RESULT: stage3-c-business")]
    pages["06-deadlock"] = (terminal("业务死锁与同序加锁对照", "2026-11-25 实测原始输出节选（各取第一轮）",
                                     concurrency), 1280, 735)

    scratch_root = options.scratch.resolve(strict=True)
    with TemporaryDirectory(prefix="kfc-c-stage3-ui-", dir=scratch_root, ignore_cleanup_errors=True) as directory:
        scratch = Path(directory).resolve()
        assert scratch.parent == scratch_root
        captures = {name: render(options.edge, scratch, name, page) for name, page in pages.items()}
    for name, data in captures.items():
        png = HERE / f"c-stage3-ui-{name}.png"
        png.write_bytes(data)
        print(f"PASS screenshot {png.name} ({len(data)} bytes)")
    print(f"RESULT: stage3-c-screenshots pass={len(captures)} fail=0")


if __name__ == "__main__":
    main()
