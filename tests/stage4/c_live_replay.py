"""C integration check. Writes receipts only in a freshly provisioned B lab."""
import argparse
import csv
import json
import re
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from threading import Barrier

import pyodbc

ROOT = Path(__file__).resolve().parents[2] / "result/stage4"
DAY = date(2026, 12, 9)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def verify_archive(folder):
    full, train, test = [rows(folder / f"{part}.csv") for part in ("full", "train", "test")]
    model = json.loads((folder / "b-model.json").read_text(encoding="utf-8"))
    require(full == train + test and len(train) == 432 and len(test) == 108, "split mismatch")
    for index, r in enumerate(full):
        day = DAY - timedelta(days=90 - index // 6)
        require((r["sale_date"], int(r["product_id"]), r["split"], int(r["weekday_no"]),
                 r["is_weekend"], r["is_holiday"], r["dataset_version"]) ==
                (day.isoformat(), index % 6 + 1, "train" if index < 432 else "test",
                 day.isoweekday(), str(day.weekday() >= 5), str(day == date(2026, 10, 1)),
                 model["dataset_version"]), f"calendar or version mismatch at {index}")
    actuals = sorted((p["product_id"], t["sale_date"], t["actual_qty"])
                     for p in model["evaluation"] for t in p["test_predictions"])
    require(actuals == sorted((int(r["product_id"]), r["sale_date"], int(r["sold_qty"]))
                              for r in test), "test actuals mismatch")
    print(folder.name, "rows", len(full), "test actuals", len(actuals),
          "units", sum(int(r["sold_qty"]) for r in full))
    return model


def replay(database, output):
    require(re.fullmatch(r"KFC_B4_C[A-Za-z0-9_]{1,31}", database), "use an isolated C lab")
    verify_archive(ROOT / "b-settled")
    model = verify_archive(ROOT / "dataset")
    for name in ("full.csv", "train.csv", "test.csv"):
        require(rows(ROOT / "dataset" / name) == rows(output / name), f"{name} differs")
    require(model == json.loads((output / "b-model.json").read_text(encoding="utf-8")), "model differs")

    def connect():
        db = pyodbc.connect(r"DRIVER={ODBC Driver 18 for SQL Server};SERVER=.\SQLEXPRESS;"
                            f"DATABASE={database};Trusted_Connection=yes;TrustServerCertificate=yes",
                            autocommit=True, timeout=8)
        db.timeout = 30
        return db

    gate = Barrier(2, timeout=15)

    def receive(ingredient):
        with closing(connect()) as worker:
            if ingredient == 1:
                gate.wait()
            try:
                worker.execute("EXEC dbo.sp_replay_prediction_receipt ?,?,N'[1,2,3,4,5,6]'",
                               DAY, ingredient)
                return "ok"
            except pyodbc.Error as exc:
                if ingredient == 1 and "(54608)" in str(exc) and "Prediction already received." in str(exc):
                    return "duplicate"
                raise

    with closing(connect()) as db:
        def query(sql):
            return [tuple(row) for row in db.execute(sql)]

        require(query("SELECT run_id,status,prediction_date,dataset_version FROM prediction_run") ==
                [(1, "SUCCESS", DAY, model["dataset_version"])] and
                not query("SELECT TOP 1 feedback_id FROM ReplenishmentFeedback"), "expected fresh model run")
        require(query("SELECT product_id,raw_qty,rounded_qty FROM prediction_result ORDER BY product_id") ==
                [(p["product_id"], Decimal(str(p["raw_qty"])), p["rounded_qty"]) for p in model["results"]],
                "stored predictions differ")
        require(query("SELECT ingredient_id,demand_qty,suggested_qty FROM prediction_suggestion ORDER BY ingredient_id")
                == [(1, 50, 50), (2, 50, 0), (3, 2220, 0), (4, 1360, 0), (5, 2550, 2550), (6, 8700, 0)],
                "recipe totals differ")
        before = query("SELECT MAX(inventory_audit_id) FROM InventoryAudit")[0][0] or 0
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = sorted(pool.map(receive, [1, 1]))
        require(outcomes == ["duplicate", "ok"], f"unexpected concurrent receipts {outcomes}")
        for ingredient in range(2, 7):
            receive(ingredient)
        require(query("""SELECT status,COUNT(*) FROM ReplenishmentFeedback WHERE run_id=1
                         GROUP BY status ORDER BY status""") == [("FAILED", 1), ("RECEIVED", 2), ("SKIPPED", 4)],
                "feedback counts differ")
        require(query("""SELECT ingredient_id,actual_qty FROM ReplenishmentFeedback
                         WHERE status='FAILED' AND reason='Prediction already received.'""") == [(1, 0)],
                "duplicate feedback missing")
        receipts = query("""SELECT f.ingredient_id,f.before_qty,f.actual_qty,f.after_qty
            FROM ReplenishmentFeedback f JOIN PurchaseOrder o ON o.purchase_order_id=f.purchase_order_id
            JOIN PurchaseOrderItem d ON d.purchase_order_id=o.purchase_order_id AND d.ingredient_id=f.ingredient_id
            JOIN Inventory i ON i.ingredient_id=f.ingredient_id
            JOIN InventoryMovement m ON m.reference_type='PURCHASE_ORDER' AND m.reference_id=o.purchase_order_id
                AND m.ingredient_id=i.ingredient_id AND m.movement_type='RECEIPT'
            JOIN AuditLog a ON a.entity_name='PurchaseOrder' AND a.entity_id=o.purchase_order_id
                AND a.action_name='RECEIVE_INVENTORY'
            WHERE f.status='RECEIVED' AND o.purchase_status='CLOSED' AND d.received_qty=f.actual_qty
                AND d.ordered_qty=f.suggested_qty AND i.on_hand_qty=f.after_qty
                AND m.on_hand_delta=f.actual_qty AND m.locked_delta=0 ORDER BY f.ingredient_id""")
        require(receipts == [(1, 40, 50, 90), (5, 1000, 2550, 3550)], "receipt or business audit mismatch")
        changes = db.execute("""SELECT ingredient_id,before_on_hand,delta_on_hand,after_on_hand
                              FROM InventoryAudit WHERE inventory_audit_id>? ORDER BY ingredient_id""", before)
        require([tuple(row) for row in changes] == receipts, "inventory audit mismatch")
        print("race", outcomes, "received=2 skipped=4 duplicate=1")
        print("RESULT: pass=12 fail=0")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    replay(args.database, args.output)
