"""Local-only server for separate store and concurrency demos."""

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from threading import Thread

from werkzeug.serving import make_server

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import create_app


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--competition", action="store_true")
    parser.add_argument("--windows", action="store_true")
    parser.add_argument("--check", action="store_true", help="Open and verify the demo windows, then close them")
    args = parser.parse_args()
    if args.check:
        args.windows = True
    guest = json.loads(
        (ROOT / ".demo/demo-v11-accounts.json").read_text(encoding="utf-8-sig")
    )["guest"]
    port = 5000 if args.competition else 5001
    os.environ.update(
        KFC_DB_SERVER=r"localhost\MSSQLSERVER2",
        KFC_DB_NAME="KFC_DEMO_V11" if args.competition else "KFC_B4_SHOWROOM",
        KFC_CUST_DB_LOGIN=guest["login"],
        KFC_CUST_DB_PASSWORD=guest["password"],
        KFC_DB_TRUST_CERT="yes",
        KFC_DB_TRUSTED_CONNECTION="no",
        KFC_DEMO_COOKIE=f"kfc_demo_{port}",
        KFC_FORECAST_SOURCE="archive" if args.competition else "sql",
    )
    app = create_app()
    app.config["DEMO_LABEL"] = "并发实验 · 低库存" if args.competition else "门店演示"
    with make_server(
        "127.0.0.1", 0 if args.windows else port, app, threaded=True
    ) as server:
        print(f"http://127.0.0.1:{server.server_port}/customer", flush=True)
        if not args.windows:
            server.serve_forever()
            return
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            subprocess.run(
                [
                    os.getenv("KFC_BROWSER_PYTHON") or shutil.which("python") or sys.executable,
                    str(ROOT / "tools/demo_windows.py"),
                    str(server.server_port),
                    *(["--check"] if args.check else []),
                ],
                check=True,
            )
        finally:
            server.shutdown()


if __name__ == "__main__":
    main()
