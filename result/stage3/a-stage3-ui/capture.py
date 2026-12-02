"""Render A's stage-3 evidence pages and terminal outputs with Edge headless.

Run from the repository root:
    .venv/Scripts/python.exe result/stage3/a-stage3-ui/capture.py
The employee password is read from the ignored `.demo/demo_store_manager.txt`;
it is never written into the HTML or the report.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import tempfile
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))

from app import create_app
from app.common.config import DbConfig
DEFAULT_EDGE = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")


def html_doc(title: str, body: str, *, width: int = 1360, height: int = 900) -> str:
    return f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<title>{title}</title><style>
body {{ margin: 0; padding: 18px 24px; font: 14px/1.6 "Microsoft YaHei", "Consolas", monospace; color:#1f2328; background:#f6f8fa; }}
pre {{ white-space: pre-wrap; word-break: break-word; background:#fff; border:1px solid #d0d7de; border-radius:8px; padding:16px; }}
h1 {{ font-size:18px; }} .muted {{ color:#656d76; font-size:12px; }}
</style></head><body><h1>{title}</h1><div class="muted">KFC-DB 第三阶段 A 域实机输出</div><pre>{body}</pre></body></html>"""


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig", errors="replace")


def render(edge: Path, html: str, out: Path, width: int, height: int) -> None:
    with tempfile.TemporaryDirectory(prefix="kfc-a-render-") as scratch:
        scratch_path = Path(scratch)
        html_path = scratch_path / (out.stem + ".html")
        html_path.write_text(html, encoding="utf-8")
        png = scratch_path / (out.stem + ".png")
        subprocess.run([
            str(edge), "--headless=new", "--disable-gpu", "--no-first-run",
            "--hide-scrollbars", "--force-device-scale-factor=1",
            f"--user-data-dir={scratch_path / 'profile'}",
            f"--window-size={width},{height}", f"--screenshot={png}", html_path.as_uri(),
        ], check=True, timeout=60, capture_output=True)
        data = png.read_bytes()
        if not data.startswith(b"\x89PNG\r\n\x1a\n") or len(data) < 3000:
            raise AssertionError(f"invalid screenshot {out.name}")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(data)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--edge", type=Path, default=DEFAULT_EDGE)
    parser.add_argument("--server", default="localhost")
    parser.add_argument("--database", default="KFC_DB")
    args = parser.parse_args()
    if not args.edge.is_file():
        raise SystemExit(f"Edge not found: {args.edge}")

    cred_path = ROOT / ".demo" / "demo_store_manager.txt"
    cred = {}
    for line in cred_path.read_text(encoding="utf-8").splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            cred[key.strip()] = value.strip()
    if not cred.get("login") or not cred.get("password"):
        raise SystemExit("missing demo login; run the local demo setup first")

    app = create_app(DbConfig(
        driver="ODBC Driver 18 for SQL Server", server=args.server,
        database=args.database, trust_server_certificate="yes",
    ))
    client = app.test_client()

    pages: dict[str, tuple[str, int, int]] = {}
    login_page = client.get("/login").get_data(as_text=True)
    pages["01-login"] = (login_page, 900, 700)

    response = client.post("/login", data={"login": cred["login"], "password": cred["password"]})
    if response.status_code != 302:
        raise SystemExit(f"login failed: HTTP {response.status_code}")
    pages["02-identity"] = (client.get("/").get_data(as_text=True), 1100, 920)
    pages["03-master-product"] = (client.get("/master/product").get_data(as_text=True), 1360, 900)
    pages["04-reports-sales"] = (
        client.get("/reports/sales?start=2026-10-01&end=2026-10-31").get_data(as_text=True),
        1360, 1000,
    )

    for name, (html, width, height) in pages.items():
        # No session secret is rendered, but redact hidden CSRF/attempt values anyway.
        html = re.sub(r'(name="(?:csrf|attempt)" value=")[^"]+', r"\1", html)
        render(args.edge, html, HERE / f"a-stage3-ui-{name}.png", width, height)
        print("PASS", f"a-stage3-ui-{name}.png")

    terminal = {
        "05-v1.1-migration": ("result/stage3/a-run-stage3-2026-11-28.txt", 1200, 980),
        "06-a-regression": ("result/stage3/a-28a-2026-11-28.txt", 1200, 1250),
        "07-merge-verification": ("result/stage3/a-verify-stage3-2026-11-28.txt", 1200, 1350),
    }
    for name, (relative, width, height) in terminal.items():
        text = read_text(ROOT / relative)
        render(args.edge, html_doc(relative, text, width=width, height=height),
               HERE / f"a-stage3-ui-{name}.png", width, height)
        print("PASS", f"a-stage3-ui-{name}.png")

    # Combine the A isolation evidence into one readable terminal sheet.
    isolation = []
    for relative in (
        "result/stage3/a-concurrency-26a-2026-11-25-setup.txt",
        "result/stage3/a-concurrency-26a-2026-11-25-dirty-ru-s1.txt",
        "result/stage3/a-concurrency-26a-2026-11-25-dirty-ru-s2.txt",
        "result/stage3/a-concurrency-26a-2026-11-25-dirty-rc-s1.txt",
        "result/stage3/a-concurrency-26a-2026-11-25-dirty-rc-s2.txt",
        "result/stage3/a-concurrency-26a-2026-11-25-nonrepeat-rc-s1.txt",
        "result/stage3/a-concurrency-26a-2026-11-25-nonrepeat-rc-s2.txt",
        "result/stage3/a-concurrency-26a-2026-11-25-nonrepeat-rr-s1.txt",
        "result/stage3/a-concurrency-26a-2026-11-25-nonrepeat-rr-s2.txt",
    ):
        isolation.append(f"===== {relative} =====\n{read_text(ROOT / relative)}")
    render(args.edge, html_doc("26a isolation sessions", "\n".join(isolation), width=1200, height=1800),
           HERE / "a-stage3-ui-08-isolation-26a.png", 1200, 1800)
    print("PASS a-stage3-ui-08-isolation-26a.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
