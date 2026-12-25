"""B's end-to-end replay. All writes except simulated history go to a NEW KFC_B4_* lab."""

import argparse
import csv
import hashlib
import json
import math
import re
import subprocess
import sys
from collections import Counter
from contextlib import closing
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from b_sales_export import ROOT, connect
from b_stage4_lab import deploy
from build_week15_dataset import catalog, history_name

OUT = ROOT / "result/stage4"


# Reviewed text from 6dc9777, also works in a submission ZIP without .git.
REVIEWED = {
    (1, 2): "3a056a8ee67046d992a0f23d9c1887a02c3f1329f2b253b40a91709fe7c303a7",
    (1, 7): "228bcaf80d6a1c9ae107d49a42113795e3662189fd0860c9bcc687239a2930ba",
    (1, 8): "7e4da349d00a5f7413dd6706789a8b34056ffb39bde699ebe622ab2249da0d8d",
    (1, 9): "dd156bdc323a1c8af376392656b91c13283e73609d7c8ee75b7eafca72d4a03e",
    (1, 15): "0ae2558ebfb05faf84e2739a737ed9316b28ac7131ec850b396bd7240473684a",
    (2, 2): "47583ec6db1e7417821f08c2226dd043e6c62fe836ae921f17feef3e391eb34c",
    (2, 7): "a8f1be71d5efcc586d67ba862b99eff0b32b3c3c5b0b87546b6ac2be024725ac",
    (2, 8): "a81915eee995f68eb5c319d88a266b0d2fdd8729acf2f15c22231f35a9589702",
    (2, 9): "d2cb3df9b3311b4b8a6b77afac083c0f39ae8f48d6c558265eb240a21fe4256c",
    (2, 15): "07df35108fe0c583e4285d885d8eb840b0f98757b4c8d36396a2ef7d6d55e33e",
}


def check(ok, message):
    if not ok:
        raise ValueError(message)


def query(db, sql, *args):
    return [tuple(r) for r in db.execute(sql, *args)]


def orders(db, end, log):
    # Execute only the five reviewed SELECT blocks from A's pinned commit.
    for n in (1, 2):

        def read(q, declaration="", *args, n=n):
            path = f"result/stage4/nl2sql-round{n}/Q{q:02}.txt"
            content = (ROOT / path).read_text(encoding="utf-8")
            check(
                hashlib.sha256(content.encode()).hexdigest() == REVIEWED[n, q],
                "Review changed SQL before replay",
            )
            (sql,) = re.findall(r"\x60{3}sql\s*(.*?)\x60{3}", content, re.DOTALL)
            return query(db, declaration + sql, *args)

        start = end - timedelta(days=89)
        (totals,) = read(2, "DECLARE @start_date date=?,@end_date date=?;", start, end)
        (expected,) = query(
            db,
            """SELECT count(distinct o.order_id),isnull(sum(i.quantity),0),
            isnull(sum(i.unit_price*i.quantity-i.discount_amount),0)
            FROM SalesOrder o JOIN SalesOrderItem i ON i.order_id=o.order_id
            WHERE o.completed_at>=? AND o.completed_at<DATEADD(day,1,?)
            AND o.order_status IN ('COMPLETED','PICKED_UP') AND i.item_role='SELLABLE' AND i.quantity>0""",
            start,
            end,
        )
        check(totals == expected, "Q02")
        methods = read(7)
        check(
            methods
            == query(
                db,
                """SELECT fulfillment_method,count(*),sum(total_amount)
            FROM SalesOrder WHERE completed_at IS NOT NULL AND order_status IN ('COMPLETED','PICKED_UP')
            GROUP BY fulfillment_method ORDER BY fulfillment_method""",
            ),
            "Q07",
        )
        payments = read(8)
        expected = query(
            db,
            """SELECT payment_method,count(*),sum(paid_amount),sum(refunded_amount)
            FROM Payment WHERE payment_status IN ('SUCCESS','REFUNDED') GROUP BY payment_method ORDER BY payment_method""",
        )
        combo = read(9)
        check(
            [(r[0], r[2], r[4]) for r in combo]
            == query(
                db,
                """SELECT p.product_id,c.child_product_id,c.quantity
            FROM Product p LEFT JOIN ComboComponent c ON p.product_id=c.combo_product_id
            WHERE p.product_type='COMBO' ORDER BY 1,2""",
            ),
            "Q09",
        )
        mobile = db.execute("""SELECT TOP 1 c.mobile FROM Customer c JOIN SalesOrder o ON o.customer_id=c.customer_id
            GROUP BY c.mobile ORDER BY count(*) DESC,c.mobile""").fetchval()
        history = read(15, "DECLARE @mobile varchar(20)=?;", mobile)
        recent = query(
            db,
            """SELECT order_no,order_status,total_amount,ordered_at FROM SalesOrder
            WHERE customer_id=(SELECT customer_id FROM Customer WHERE mobile=?) ORDER BY ordered_at DESC,order_id DESC""",
            mobile,
        )
        if n == 2:
            check(
                payments == expected
                and history == recent
                and not read(15, "DECLARE @mobile varchar(20)='';"),
                "Q08/Q15",
            )
        log.append(
            f"round={n} Q02={totals[0]} orders/{totals[1]} units/{totals[2]} net "
            f"Q07={len(methods)} groups Q08={sum(r[1] for r in payments)} payments/"
            f"{sum(r[3] for r in payments)} refunded match={payments == expected} "
            f"Q09={len(combo)} components Q15={len(history)} orders match={history == recent}"
        )


def run_tool(name, args, extra, failure=False):
    cmd = [
        sys.executable,
        "-X",
        "utf8",
        str(ROOT / "tools" / name),
        "--server",
        args.server,
        "--database",
        args.database,
        *extra,
    ]
    run = subprocess.run(cmd, check=False, cwd=ROOT, capture_output=True, encoding="utf-8")
    check(run.returncode == int(failure), run.stdout + run.stderr)
    print(run.stdout, flush=True)


def verify(db, model, log):
    rows = db.execute("SELECT * FROM Stage4DailySales ORDER BY sale_date,product_id").fetchall()
    run = db.execute("SELECT TOP 1 * FROM prediction_run ORDER BY run_id DESC").fetchone()
    check(
        run.status == "SUCCESS"
        and run.failure_reason is None
        and {r.dataset_version for r in rows} == {run.dataset_version} == {model["dataset_version"]}
        and run.train_start == rows[0].sale_date
        and run.train_end == rows[0].sale_date + timedelta(days=71)
        and run.prediction_date == rows[-1].sale_date + timedelta(days=1),
        "Run metadata",
    )
    log.append(
        f"run={run.run_id} version={run.dataset_version} train={run.train_start}..{run.train_end} next={run.prediction_date}"
    )
    result = {
        r.product_id: r for r in db.execute("SELECT * FROM prediction_result WHERE run_id=?", run.run_id)
    }
    check(
        set(result) == {r.product_id for r in rows} == {r["product_id"] for r in model["evaluation"]},
        "Product scope",
    )
    for p, ev in zip(model["results"], model["evaluation"], strict=True):
        pid = p["product_id"]
        d = result[pid]
        hist = {r.sale_date: r.sold_qty for r in rows if r.product_id == pid}
        check(
            ev["product_id"] == pid
            and ev["train_rows"] == 72
            and ev["test_rows"] == 18
            and d.raw_qty == Decimal(str(p["raw_qty"]))
            and d.predicted_qty == max(0, d.raw_qty)
            and d.rounded_qty == math.ceil(d.predicted_qty) == p["rounded_qty"],
            "Prediction mismatch",
        )

        # Independently reconstruct each feature using only days before the target.
        def forecast(day, hist=hist, p=p):
            prev = [hist.get(day - timedelta(days=i), 0) for i in range(1, 8)]
            features = [
                1,
                day.weekday() / 6,
                day.weekday() >= 5,
                (day.month, day.day) == (10, 1),
                *prev[:3],
                sum(prev) / 7,
            ]
            coeff = p["coefficients"]
            keys = ("intercept", "weekday", "weekend", "holiday", "lag1", "lag2", "lag3", "avg7")
            return sum(x * coeff[k] for x, k in zip(features, keys, strict=True))

        errors = []
        check(len(ev["test_predictions"]) == 18, "Test count")
        for i, t in enumerate(ev["test_predictions"], 1):
            day = run.train_end + timedelta(days=i)
            check(
                t["sale_date"] == day.isoformat()
                and t["actual_qty"] == hist[day]
                and math.isclose(t["predicted_raw"], forecast(day), abs_tol=1e-8, rel_tol=1.01e-6)
                and t["predicted_qty"] == max(0, t["predicted_raw"]),
                "Test leakage or labels",
            )
            errors.append(t["predicted_qty"] - hist[day])
        check(
            round(sum(map(abs, errors)) / 18, 6) == ev["mae"]
            and round(math.sqrt(sum(x * x for x in errors) / 18), 6) == ev["rmse"]
            and math.isclose(float(d.raw_qty), forecast(run.prediction_date), abs_tol=1e-8, rel_tol=1.01e-6),
            "Metrics",
        )
        log.append(
            f"product={pid} raw={d.raw_qty} predicted={d.predicted_qty} rounded={d.rounded_qty} MAE={ev['mae']} RMSE={ev['rmse']}"
        )
    recipes = catalog(db)[2]
    usage = {
        (p, i): u
        for p, i, u in query(
            db,
            "SELECT product_id,ingredient_id,qty_per_sale FROM prediction_usage WHERE run_id=?",
            run.run_id,
        )
    }
    check(usage == {(p, i): u for p in result for i, u in recipes[p].items()}, "BOM and combo expansion")
    demand = Counter()
    for (pid, i), u in usage.items():
        demand[i] += result[pid].rounded_qty * u
    suggestions = db.execute(
        "SELECT * FROM prediction_suggestion WHERE run_id=? ORDER BY ingredient_id", run.run_id
    ).fetchall()
    check(set(demand) == {s.ingredient_id for s in suggestions}, "Ingredient scope")
    for s in suggestions:
        check(
            s.demand_qty == demand[s.ingredient_id]
            and s.suggested_qty == max(0, s.demand_qty + s.safety_stock_qty - s.available_qty),
            "Suggestion formula",
        )
    return run, sorted(result), suggestions


def replay(db, run, products, suggestions, log):
    def snapshot():
        return [
            query(db, f"SELECT * FROM dbo.{table} ORDER BY 1")
            for table in (
                "Inventory",
                "PurchaseOrder",
                "PurchaseOrderItem",
                "InventoryMovement",
                "ReplenishmentSuggestion",
            )
        ]

    def receipt(s, error=None, scope=products, day=run.prediction_date):
        before = snapshot()
        key = db.execute("SELECT COALESCE(MAX(feedback_id),0) FROM ReplenishmentFeedback").fetchval()
        try:
            cur = db.execute(
                "EXEC dbo.sp_replay_prediction_receipt ?,?,?", day, s.ingredient_id, json.dumps(scope)
            )
            while cur.nextset():
                pass
            check(error is None, f"Expected rejection {error}")
        except Exception as exc:
            if not error or f"({error})" not in str(exc):
                raise
        feedback = db.execute("SELECT * FROM ReplenishmentFeedback WHERE feedback_id>?", key).fetchall()
        check(
            len(feedback) == 1 and db.execute("SELECT @@TRANCOUNT").fetchval() == 0,
            "Feedback/transaction count",
        )
        f = feedback[0]
        check(
            f.ingredient_id == s.ingredient_id
            and f.prediction_date == day
            and f.run_id == (None if error == 54604 else run.run_id),
            "Feedback run",
        )
        if error:
            check(
                f.status == "FAILED"
                and f.reason
                and f.actual_qty == 0
                and f.purchase_order_id is None
                and before == snapshot(),
                "Rollback failed",
            )
            log.append(
                f"feedback={f.feedback_id} error={error} FAILED reason={f.reason} unchanged=5 tables open_tx=0"
            )
            return
        check(
            f.suggested_qty == f.actual_qty == s.suggested_qty
            and f.after_qty == f.before_qty + f.actual_qty
            and db.execute(
                "SELECT on_hand_qty FROM Inventory WHERE ingredient_id=?", s.ingredient_id
            ).fetchval()
            == f.after_qty,
            "Stock delta",
        )
        if s.suggested_qty:
            check(
                f.status == "RECEIVED"
                and query(
                    db,
                    """SELECT p.purchase_status,m.on_hand_delta
                  FROM PurchaseOrder p JOIN InventoryMovement m ON m.reference_type='PURCHASE_ORDER'
                  AND m.reference_id=p.purchase_order_id AND m.movement_type='RECEIPT'
                  WHERE p.purchase_order_id=? AND m.ingredient_id=?""",
                    f.purchase_order_id,
                    f.ingredient_id,
                )
                == [("CLOSED", f.actual_qty)],
                "Purchase order and movement",
            )
        else:
            check(f.status == "SKIPPED" and before == snapshot(), "Zero suggestion")
        log.append(
            f"feedback={f.feedback_id} run={f.run_id} ingredient={s.ingredient_id} demand={s.demand_qty} "
            f"safety={s.safety_stock_qty} available={s.available_qty} suggested={s.suggested_qty} "
            f"actual={f.actual_qty} stock={f.before_qty}->{f.after_qty} PO={f.purchase_order_id} {f.status}"
        )

    positive = next(s for s in suggestions if s.suggested_qty > 0)
    check(any(not s.suggested_qty for s in suggestions), "Need a zero fixture")
    receipt(positive, 54604, day=run.prediction_date + timedelta(days=1))
    receipt(positive, 54605, scope=products[:-1])
    db.execute("""CREATE TRIGGER dbo.b_lab_fail_receipt ON dbo.ReplenishmentFeedback AFTER INSERT AS
        IF EXISTS(SELECT 1 FROM inserted WHERE status='RECEIVED')
            THROW 54709,'B lab: injected after receipt, before commit',1;""")
    try:
        receipt(positive, 54709)
    finally:
        db.execute("DROP TRIGGER dbo.b_lab_fail_receipt")
    for s in suggestions:
        receipt(s)
    receipt(positive, 54608)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--server", default=r"localhost\MSSQLSERVER2")
    parser.add_argument("--database", default="KFC_B4_REPLAY")
    parser.add_argument("--catalog-db", default="KFC_DEMO_V11")
    parser.add_argument("--end-date", type=date.fromisoformat, default=date(2026, 12, 8))
    parser.add_argument("--history-db", help="Simulation database (default: <database>_HISTORY)")
    parser.add_argument("--output", type=Path, default=OUT, help="Root for b-settled/ and dataset/")
    parser.add_argument("--dashboard", action="store_true", help="Include manager dashboard in the new lab")
    args = parser.parse_args()
    output = args.output.resolve()
    try:
        history = history_name(args.database, args.catalog_db, args.history_db)
    except ValueError as exc:
        parser.error(str(exc))
    log = []
    with closing(connect(args.server, args.catalog_db)) as source:
        orders(source, args.end_date, log)
    deploy(args.server, args.database, dashboard=args.dashboard)
    with closing(connect(args.server, args.database, autocommit=True)) as db:
        db.execute(
            "CREATE USER b_lab_writer WITHOUT LOGIN; ALTER ROLE prediction_writer ADD MEMBER b_lab_writer;"
        )
        for settled in (True, False):
            out = output / ("b-settled" if settled else "dataset")
            run_tool(
                "build_week15_dataset.py",
                args,
                [
                    "--history-db",
                    history,
                    "--output",
                    str(out),
                    "--catalog-db",
                    args.catalog_db,
                    "--end-date",
                    args.end_date.isoformat(),
                    *(["--settled"] if settled else []),
                ],
            )
            db.execute("EXECUTE AS USER='b_lab_writer'")
            try:
                check(
                    query(
                        db,
                        """SELECT HAS_PERMS_BY_NAME('dbo.Stage4DailySales','OBJECT','SELECT'),
                    HAS_PERMS_BY_NAME('dbo.Stage4DailySales','OBJECT','UPDATE'),
                    HAS_PERMS_BY_NAME('dbo.sp_write_prediction','OBJECT','EXECUTE'),
                    COALESCE(HAS_PERMS_BY_NAME('dbo.sp_replay_prediction_receipt','OBJECT','EXECUTE'),0)""",
                    )
                    == [(1, 0, 1, 0)],
                    "Writer permissions",
                )
            finally:
                db.execute("REVERT")
            model = out / "b-model.json"
            tomorrow = args.end_date + timedelta(days=1)
            options = ["--test-days", "18", "--out", str(model), "--write"]
            if (tomorrow.month, tomorrow.day) == (10, 1):
                options.extend(["--holiday", tomorrow.isoformat()])
            run_tool("train_predict.py", args, options)
            run, products, suggestions = verify(db, json.loads(model.read_text(encoding="utf-8")), log)
        db.execute("""CREATE VIEW dbo.b_lab_short AS SELECT * FROM dbo.Stage4DailySales
            WHERE sale_date < DATEADD(day,3,(SELECT MIN(sale_date) FROM dbo.Stage4DailySales))""")
        try:
            run_tool(
                "train_predict.py",
                args,
                [
                    "--sales-table",
                    "dbo.b_lab_short",
                    "--write",
                    "--dataset-version",
                    "b-short-test",
                    "--prediction-date",
                    run.prediction_date.isoformat(),
                    "--out",
                    str(output / "dataset/b-short-unexpected.json"),
                ],
                True,
            )
        finally:
            db.execute("DROP VIEW dbo.b_lab_short")
        check(
            query(
                db,
                """SELECT status,(SELECT COUNT(*) FROM prediction_result p WHERE p.run_id=r.run_id)
            FROM prediction_run r WHERE dataset_version='b-short-test' AND failure_reason IS NOT NULL""",
            )
            == [("FAILED", 0)]
            and query(
                db,
                "SELECT DISTINCT run_id FROM v_latest_prediction WHERE prediction_date=?",
                run.prediction_date,
            )
            == [(run.run_id,)],
            "Failure shadowed valid run",
        )
        log.append(
            f"writer SELECT/EXECUTE only; short training FAILED rows=0; latest successful run={run.run_id}"
        )
        replay(db, run, products, suggestions, log)
        trace = db.execute(
            """SELECT r.run_id,r.dataset_version,r.prediction_date,p.product_id,p.rounded_qty,
            u.ingredient_id,u.qty_per_sale,p.rounded_qty*u.qty_per_sale AS contribution,
            s.demand_qty,s.suggested_qty,f.status,f.actual_qty,f.before_qty,f.after_qty,f.purchase_order_id,
            m.inventory_movement_id,m.on_hand_delta
            FROM prediction_run r JOIN prediction_result p ON p.run_id=r.run_id
            JOIN prediction_usage u ON u.run_id=r.run_id AND u.product_id=p.product_id
            JOIN prediction_suggestion s ON s.run_id=r.run_id AND s.ingredient_id=u.ingredient_id
            JOIN ReplenishmentFeedback f ON f.run_id=r.run_id AND f.ingredient_id=s.ingredient_id
            LEFT JOIN InventoryMovement m ON m.reference_type='PURCHASE_ORDER' AND m.reference_id=f.purchase_order_id
                AND m.ingredient_id=f.ingredient_id AND m.movement_type='RECEIPT'
            WHERE r.run_id=? AND f.status IN ('RECEIVED','SKIPPED') ORDER BY p.product_id,u.ingredient_id""",
            run.run_id,
        )
        with (output / "dataset/b-trace.csv").open("w", encoding="utf-8-sig", newline="") as file:
            writer = csv.writer(file, lineterminator="\n")
            writer.writerow([c[0] for c in trace.description])
            writer.writerows(trace)
        check(
            db.execute("SELECT COUNT(*) FROM prediction_usage WHERE run_id=?", run.run_id).fetchval()
            == len((output / "dataset/b-trace.csv").read_text(encoding="utf-8-sig").splitlines()) - 1,
            "Trace coverage",
        )
        db.execute("DROP USER b_lab_writer")
        check(
            db.execute(
                "SELECT COUNT(*) FROM SchemaVersion WHERE version_code='v1.3' AND object_digest=dbo.fn_stage2_schema_digest()"
            ).fetchval()
            == 1,
            "Schema drift",
        )
        log.append("v1.3 digest matches after cleanup")
    log.append(
        "PASS: two sources, two rounds, model, writeback, recipe, failure isolation, receipt and rollback"
    )
    (output / "dataset/b-integration.txt").write_text("\n".join(log) + "\n", encoding="utf-8")
    print("\n".join(log))


if __name__ == "__main__":
    main()
