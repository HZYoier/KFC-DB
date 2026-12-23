"""Publish one current snapshot and reconcile exports with C's checker."""

import csv
import io
import re
import runpy
from contextlib import closing, redirect_stdout
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import pyodbc

ROOT = Path(__file__).resolve().parents[1]


def connect(server, database, **kwargs):
    if any(c in server + database for c in ";{}"):
        raise ValueError("Invalid connection option")
    return pyodbc.connect(
        "DRIVER={ODBC Driver 18 for SQL Server};"
        f"SERVER={server};DATABASE={database};"
        "Trusted_Connection=yes;TrustServerCertificate=yes;",
        timeout=5,
        **kwargs,
    )


def reference(server, source, start):
    # C pins SQLEXPRESS in settled_sales. Bind just this module's connection
    # factory to the selected source, keeping the actual query and checks.
    checker = runpy.run_path(str(ROOT / "result/stage4/c-product-inventory/check_dataset.py"))

    def local_connect(_dsn, **options):
        return connect(server, source, autocommit=options["autocommit"])

    checker["settled_sales"].__globals__["pyodbc"] = SimpleNamespace(connect=local_connect)
    return checker, *checker["settled_sales"](start, start + timedelta(days=90))


def publish(server, target, source, end, output, synthetic=False, sold=None):
    if not re.fullmatch(r"KFC_B4_\w+", target) or not re.fullmatch(r"\w+", source):
        raise ValueError("Choose an isolated KFC_B4_* forecast database and a simple source name")
    start = end - timedelta(days=89)
    checker, sales, eligible = reference(server, source, start)
    query = (ROOT / "sql/stage4/feature_dataset.sql").read_text(encoding="utf-8-sig")
    query = query.replace("/*source*/", f"[{source}].")
    with closing(connect(server, target)) as db:
        if not db.execute("SELECT OBJECT_ID('dbo.Stage4DailySales','U')").fetchval():
            raise ValueError("Deploy sql/stage4/30b_daily_sales.sql before run_stage4")
        db.execute("SET NOCOUNT ON; EXEC sys.sp_set_session_context N'b_end', ?;", end)
        db.execute("EXEC sys.sp_set_session_context N'b_source', ?;", "sim15026" if synthetic else "settled")
        if synthetic:
            db.execute(f"""
                SELECT i.sale_date,r.product_id,
                  MIN(CONVERT(int,FLOOR((i.opening_on_hand-i.opening_locked)/r.usage_qty))) capacity
                INTO #opening FROM [{source}].dbo.InventoryDaily i
                JOIN [{source}].dbo.ProductRecipe r ON r.ingredient_id=i.ingredient_id
                GROUP BY i.sale_date,r.product_id""")
        cur = db.execute(query)
        fields = [column[0] for column in cur.description]
        rows = cur.fetchall()
        if len(rows) != len(eligible) * 90 or len({r.dataset_version for r in rows}) != 1:
            raise ValueError("Grid or version mismatch")
        holidays = set()
        for r in rows:
            day = r.sale_date
            if (day.month, day.day) == (10, 1):
                holidays.add(day)
            if (
                r.weekday_no != day.isoweekday()
                or r.is_weekend != (day.weekday() >= 5)
                or r.is_holiday != (day in holidays)
                or r.split != ("train" if (day - start).days < 72 else "test")
                or sales.get((r.product_id, day), 0) != r.sold_qty
            ):
                raise ValueError(f"Feature or label mismatch {day}/{r.product_id}")
            if synthetic and (sold[day, r.product_id] != r.sold_qty or r.opening_sellable_units is None):
                raise ValueError("Simulation mismatch")
        if synthetic and not any(r.sold_qty == 0 for r in rows):
            raise ValueError("Missing zero-sales fixtures")
        output.mkdir(parents=True, exist_ok=True)
        exports = []
        for part in ("full", "train", "test"):
            path = output / f"{part}.csv"
            with path.open("w", encoding="utf-8-sig", newline="") as f:
                writer = csv.writer(f, lineterminator="\n")
                writer.writerow(fields)
                writer.writerows(r for r in rows if part == "full" or r.split == part)
            exports.append(checker["read_export"](path, ("product_id", "sale_date", "sold_qty")))
        log = io.StringIO()
        with redirect_stdout(log):
            print(f"source={source} target={target} version={rows[0].dataset_version}")
            print(f"train={start}..{start + timedelta(days=71)} test={start + timedelta(days=72)}..{end}")
            if holidays:
                checker["check_exports"](*exports, start, holidays, sales, eligible)
            else:
                # C requires all three calendar groups. Never invent a holiday.
                full, train, test = exports
                if (
                    train | test != full
                    or set(train) & set(test)
                    or len(train) != len(eligible) * 72
                    or any(
                        full.get((p, start + timedelta(days=i)))
                        != sales.get((p, start + timedelta(days=i)), 0)
                        for p in eligible
                        for i in range(90)
                    )
                ):
                    raise ValueError("Sales or split mismatch")
                print("No holiday in window. Grid and sales reconciled without C's holiday mean.")
        db.commit()
    print(log.getvalue())
    (output / "b-reconciliation.txt").write_text(log.getvalue(), encoding="utf-8")
    return rows
