"""Replay only the reviewed Q11-Q14 blocks from A's fixed revision on a fresh seed."""
import re
import subprocess
from pathlib import Path

import pyodbc

ROOT = Path(__file__).resolve().parents[3]


def query(round_no, question):
    path = f"result/stage4/nl2sql-round{round_no}/Q{question}.txt"
    reviewed = subprocess.check_output(["git", "show", f"6dc9777:{path}"], cwd=ROOT)
    content = (ROOT / path).read_text(encoding="utf-8")
    if content != reviewed.decode("utf-8").replace("\r\n", "\n"):
        raise ValueError(f"Review changed SQL before running {path}")
    sql, = re.findall(r"\x60{3}sql\s*(.*?)\x60{3}", content, re.S)
    return sql


def check():
    conn = pyodbc.connect(r"DRIVER={ODBC Driver 18 for SQL Server};SERVER=.\SQLEXPRESS;"
                          "DATABASE=KFC_DB;Trusted_Connection=yes;TrustServerCertificate=yes")
    try:
        cur = conn.cursor()
        facts = {tuple(row) for row in cur.execute(
            "SELECT ingredient_id,movement_type,SUM(on_hand_delta),SUM(locked_delta) "
            "FROM dbo.InventoryMovement GROUP BY ingredient_id,movement_type")}
        for n in (1, 2):
            results = [cur.execute(query(n, q)).fetchall() for q in range(11, 15)]
            low, pending, orders, moves = results
            actual = {(m.ingredient_id, m.movement_type, m.total_on_hand_delta,
                       m.total_locked_delta) for m in moves}
            extra = set() if n == 1 else {(5, None, 0, 0), (6, None, 0, 0)}
            if (low or pending or [tuple(r[2:]) for r in orders] != [(2, 2, 0)]
                    or len(facts) != 13 or actual != facts | extra or len(actual) != len(moves)):
                raise ValueError(f"round {n}: unexpected seed results")
            print(f"round {n}: rows={[len(r) for r in results]}")
        cur.execute("INSERT dbo.Ingredient(ingredient_name,unit_name,safety_stock_qty,status) "
                    "VALUES(N'C17-probe',N'kg',10,'INACTIVE')")
        for n, expected in ((1, []), (2, [10])):
            if [r.shortage_qty for r in cur.execute(query(n, 11))] != expected:
                raise ValueError(f"round {n}: unexpected inactive ingredient result")
            print(f"round {n}: inactive shortages={expected}")
    finally:
        conn.rollback()
        conn.close()
    print("RESULT: pass=10 fail=0")


if __name__ == "__main__":
    check()
