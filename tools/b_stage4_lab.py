"""Provision a NEW teaching database. Never overwrite an existing database."""

import argparse
import re
import subprocess
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from b_sales_export import ROOT, connect


def deploy(server, name, *, dashboard=False):
    if not re.fullmatch(r"KFC_B4_[A-Za-z0-9_]{1,32}", name):
        raise ValueError("Use an unused KFC_B4_* lab name")
    with closing(connect(server, "master")) as db:
        if db.execute("SELECT DB_ID(?)", name).fetchval() is not None:
            raise ValueError("Database already exists, choose another lab name")
    entries = (
        "stage1/run_all",
        "stage2/capture_baseline",
        "stage2/run_migration",
        "stage3/run_stage3",
        "stage4/30b_daily_sales",
        "stage4/run_stage4",
        "stage4/33_restock_transaction",
    )
    with TemporaryDirectory() as tmp:
        for path in (ROOT / "sql").glob("stage[1-4]/*.sql"):
            dest = Path(tmp) / path.relative_to(ROOT)
            dest.parent.mkdir(parents=True, exist_ok=True)
            source = path.read_text(encoding="utf-8-sig")
            if dashboard and path.name == "33_restock_transaction.sql":
                # Include optional read-only view procedure in the v1.3 lab digest.
                anchor = "INSERT dbo.SchemaVersion("
                if source.count(anchor) != 1:
                    raise ValueError("Check v1.3 migration before installing the dashboard")
                source = source.replace(anchor, ":r sql/stage4/34_manager_dashboard.sql\n" + anchor)
            dest.write_text(re.sub(r"\bKFC_DB\b", name, source, flags=re.IGNORECASE), encoding="utf-8")
        for entry in entries:
            cmd = [
                "sqlcmd",
                "-S",
                server,
                "-E",
                "-C",
                "-f",
                "65001",
                "-I",
                "-b",
                "-i",
                f"sql/{entry}.sql",
                "-v",
                "SourceBaseline=B_stage4",
                "ConfirmAppStopped=YES",
            ]
            if entry == "stage4/30b_daily_sales":
                cmd[1:1] = ["-d", name]
            run = subprocess.run(cmd, check=False, cwd=tmp, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            if run.returncode:
                raise RuntimeError(run.stdout.decode("utf-8", "replace")[-1500:])
            print(name, entry, "PASS", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--server", default=r"localhost\MSSQLSERVER2")
    parser.add_argument("--database", default="KFC_B4_LAB")
    args = parser.parse_args()
    deploy(args.server, args.database)
