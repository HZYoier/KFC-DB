"""Execute one NL2SQL round and record read-only baseline plus rolled-back probes.

Usage (from the repository root, with the project's pyodbc available):

    ./.venv/Scripts/python.exe tools/check_nl2sql.py --round 1

The runner extracts the ```sql block from each Qxx.txt, refuses anything that
is not a single SELECT, binds only the named caller parameters, and writes
execution-baseline.txt and execution-probes.txt next to the answers.

Baseline queries run against the current KFC_DB state and never write.
Probes temporarily change existing rows inside one transaction so latent
problems (multi-category fan-out, wrong member-level literal, refunded payment
scope, locked stock below safety) become observable; every probe is rolled
back and the original values are re-read. Nothing is committed.
"""

from __future__ import annotations

import argparse
import re
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import pyodbc

ROOT = Path(__file__).resolve().parents[1]
FORBIDDEN = re.compile(
    r"\b(INSERT|UPDATE|DELETE|MERGE|DROP|ALTER|CREATE|TRUNCATE|EXEC|EXECUTE|USE|GRANT|REVOKE|DENY|"
    r"DBCC|WAITFOR|OPENROWSET|OPENQUERY|BULK|INTO)\b", re.I
)
PARAMS = re.compile(r"(?<![\w@])@([A-Za-z_]\w*)")
# Caller-side declarations for the parameters used by the test cases.
DECLARATIONS = {
    "start_date": "DATE = '2026-10-01'",
    "end_date": "DATE = '2026-10-31'",
    "product_id": "BIGINT = 1",
    "mobile": "VARCHAR(20) = '13900000001'",
}


def extract_sql(answer: str) -> str:
    blocks = re.findall(r"```sql\s*(.*?)```", answer, re.S | re.I)
    if len(blocks) != 1:
        raise ValueError(f"expected exactly one ```sql block, found {len(blocks)}")
    return blocks[0].strip()


def strip_for_validation(sql: str) -> str:
    s = re.sub(r"/\*.*?\*/", " ", sql, flags=re.S)
    s = re.sub(r"--[^\n]*", " ", s)
    s = re.sub(r"N?'(?:''|[^'])*'", "''", s)
    return s


def validate_read_only(sql: str) -> None:
    s = strip_for_validation(sql).strip()
    if not re.match(r"^(SELECT|WITH)\b", s, re.I):
        raise ValueError("not a SELECT/WITH statement")
    if FORBIDDEN.search(s):
        raise ValueError(f"forbidden token: {FORBIDDEN.search(s).group(0)}")
    if ";" in s.rstrip().rstrip(";"):
        raise ValueError("multiple statements are not allowed")


def params_in(sql: str) -> list[str]:
    seen = []
    for name in PARAMS.findall(strip_for_validation(sql)):
        if name not in seen:
            seen.append(name)
    return seen


def bind(sql: str, overrides: dict[str, str] | None = None) -> tuple[str, dict[str, str]]:
    overrides = overrides or {}
    names = params_in(sql)
    unknown = [n for n in names if n not in DECLARATIONS]
    if unknown:
        raise ValueError(f"no test declaration for parameters: {', '.join(unknown)}")
    decls = {n: overrides.get(n, DECLARATIONS[n]) for n in names}
    prefix = "".join(f"DECLARE @{n} {decls[n]};\n" for n in names)
    return prefix + sql, decls


def cell(value) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, datetime):
        return value.isoformat(sep=" ")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return format(value, "f")
    return str(value).replace("\t", "\\t").replace("\r", "\\r").replace("\n", "\\n")


def fetch(cur, batch: str) -> tuple[list[str], list[list[str]]]:
    cur.execute(batch)
    cols = [d[0] for d in cur.description]
    rows = [[cell(v) for v in row] for row in cur.fetchall()]
    return cols, rows


def format_result(tag: str, cols: list[str], rows: list[list[str]], note: str = "") -> str:
    lines = [f"[{tag}] rows={len(rows)}" + (f" | {note}" if note else "")]
    lines.append("columns: " + " | ".join(cols))
    for i, row in enumerate(rows, 1):
        lines.append(f"row {i}: " + " | ".join(row))
    if not rows:
        lines.append("(empty set)")
    return "\n".join(lines)


def connect(server: str, database: str, autocommit: bool):
    cs = (
        "DRIVER={ODBC Driver 18 for SQL Server};"
        f"SERVER={server};DATABASE={database};Trusted_Connection=yes;"
        "Encrypt=yes;TrustServerCertificate=yes;"
    )
    return pyodbc.connect(cs, autocommit=autocommit, timeout=10)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--round", type=int, choices=(1, 2), required=True)
    parser.add_argument("--server", default="localhost")
    parser.add_argument("--database", default="KFC_DB")
    parser.add_argument("--server-name", default="localhost (本机 SQL Server)", help="label written to the log")
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()
    out = args.out or ROOT / "result" / "stage4" / f"nl2sql-round{args.round}"
    answers = {}
    for i in range(1, 16):
        label = f"Q{i:02d}"
        p = out / f"{label}.txt"
        if not p.is_file():
            print(f"{label}: missing {p}")
            return 2
        sql = extract_sql(p.read_text(encoding="utf-8"))
        validate_read_only(sql)
        answers[label] = sql

    conn = connect(args.server, args.database, autocommit=True)
    cur = conn.cursor()
    cur.execute("SELECT DB_NAME(), CAST(SERVERPROPERTY('ProductVersion') AS VARCHAR(50))")
    dbname, product_version = cur.fetchone()
    cur.execute("SELECT TOP (1) version_code FROM SchemaVersion ORDER BY applied_at DESC")
    version = cur.fetchone()[0]
    lines = [
        f"# NL2SQL round {args.round} execution baseline",
        f"# database={dbname} schema_version={version} sql_server={product_version} server={args.server_name}",
        "# mode=SELECT only; caller parameters declared only for the test batch",
        "",
    ]
    failed = 0
    cases = [("Q01", None), ("Q02", None),
             ("Q02", {"start_date": "DATE = '2030-01-01'", "end_date": "DATE = '2030-01-02'"})]
    cases += [(f"Q{i:02d}", None) for i in range(3, 11)]
    cases += [(f"Q{i:02d}", None) for i in range(11, 16)]
    if args.round == 2:
        cases.append(("Q15", {"mobile": "VARCHAR(20) = '13800000000'"}))
    for label, overrides in cases:
        sql = answers[label]
        try:
            batch, decls = bind(sql, overrides)
            cols, rows = fetch(cur, batch)
        except Exception as exc:  # record the database error as evidence
            failed += 1
            lines += [f"[{label}] ERROR {type(exc).__name__}: {exc}", ""]
            continue
        param_note = "params: " + ", ".join(f"@{k} {v}" for k, v in decls.items()) if decls else "params: none"
        if overrides:
            param_note += " (alternate case)"
        tag = label + (" alt" if overrides else "")
        lines += [format_result(tag, cols, rows, param_note), ""]
    (out / "execution-baseline.txt").write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    print(f"baseline: wrote {out / 'execution-baseline.txt'} failed={failed}")

    # Rolled-back probes. Each tuple: label, title, mutations, verification SQL + expected value.
    probes = [
        ("Q04", "product 3 (two categories, primary=小食饮品) becomes a settled sale",
         ["UPDATE SalesOrderItem SET product_id = 3 WHERE order_item_id = 1"],
         ("SELECT product_id FROM SalesOrderItem WHERE order_item_id = 1", 1)),
        ("Q05", "two ACTIVE customers in level 1 have 28 and 29 points (true mean 28.5)",
         ["UPDATE Customer SET current_points = 28, member_level_id = 1 WHERE customer_id = 1",
          "UPDATE Customer SET current_points = 29, member_level_id = 1 WHERE customer_id = 2"],
         ("SELECT CAST((SELECT member_level_id FROM Customer WHERE customer_id = 2) AS VARCHAR(10)) "
          "+ '|' + CAST((SELECT current_points FROM Customer WHERE customer_id = 2) AS VARCHAR(10)) "
          "+ '|' + CAST((SELECT current_points FROM Customer WHERE customer_id = 1) AS VARCHAR(10))", "2|500|28")),
        ("Q06", "existing ordering customer 1 is a 金卡会员",
         ["UPDATE Customer SET member_level_id = 3 WHERE customer_id = 1"],
         ("SELECT member_level_id FROM Customer WHERE customer_id = 1", 1)),
        ("Q08", "second CASH payment is fully refunded (status=REFUNDED, refunded=paid)",
         ["UPDATE Payment SET payment_status = 'REFUNDED', refunded_amount = paid_amount, "
          "refunded_at = '2026-10-04T17:00:00' WHERE payment_id = 2"],
         ("SELECT payment_status FROM Payment WHERE payment_id = 2", "SUCCESS")),
        ("Q11", "ingredient 2 locked so available 37 < safety 40 while on_hand 398; a temporary ingredient has no Inventory row",
         ["UPDATE Inventory SET locked_qty = 361 WHERE ingredient_id = 2",
          "INSERT INTO Ingredient (ingredient_name, unit_name, safety_stock_qty, status) "
          "VALUES (N'__NL2SQL_PROBE_ING__', N'克', 10, 'ACTIVE')"],
         ("SELECT CAST((SELECT COUNT(*) FROM Ingredient WHERE ingredient_name = N'__NL2SQL_PROBE_ING__') AS VARCHAR(10)) "
          "+ '|' + CAST((SELECT locked_qty FROM Inventory WHERE ingredient_id = 2) AS VARCHAR(30))", "0|0.000")),
    ]
    plines = [
        f"# NL2SQL round {args.round} rolled-back probes",
        f"# database={dbname} schema_version={version}",
        "# each probe: mutate inside a transaction, run generated SQL, ROLLBACK, verify originals",
        "",
    ]
    for label, title, mutations, (verify_sql, expected) in probes:
        sql = answers[label]
        tconn = connect(args.server, args.database, autocommit=False)
        try:
            tcur = tconn.cursor()
            for statement in mutations:
                tcur.execute(statement)
            batch, decls = bind(sql)
            cols, rows = fetch(tcur, batch)
            tconn.rollback()
        except Exception as exc:
            tconn.rollback()
            failed += 1
            plines += [f"[{label}] probe={title}", f"ERROR {type(exc).__name__}: {exc}", ""]
            tconn.close()
            continue
        finally:
            try:
                tconn.close()
            except Exception:
                pass
        vconn = connect(args.server, args.database, autocommit=True)
        actual = vconn.cursor().execute(verify_sql).fetchone()[0]
        vconn.close()
        restored = actual == expected
        if not restored:
            failed += 1
        param_note = ("params: " + ", ".join(f"@{k} {v}" for k, v in decls.items())) if decls else "params: none"
        plines += [f"[{label}] probe={title}", format_result(label + " probe", cols, rows, param_note),
                   f"rollback_verified={restored} (restored value={actual!r})", ""]
    (out / "execution-probes.txt").write_text("\n".join(plines).rstrip() + "\n", encoding="utf-8")
    print(f"probes: wrote {out / 'execution-probes.txt'} failed={failed}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
