"""Build and export the SQL Server Week 15 synthetic daily-sales dataset."""

import argparse
import re
from collections import Counter
from contextlib import closing
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from random import Random

from b_sales_export import ROOT, connect, publish

TABLES = (
    "SaleCalendar",
    "Product",
    "Ingredient",
    "ProductRecipe",
    "SalesOrder",
    "SalesOrderItem",
    "InventoryDaily",
)
DAYS = 90
SEED = 15026


def catalog(connection):
    products = [
        tuple(row)
        for row in connection.execute(
            "SELECT product_id, product_name, product_type FROM dbo.Product WHERE status='ACTIVE' ORDER BY product_id"
        )
    ]
    ingredients = [
        tuple(row)
        for row in connection.execute(
            "SELECT ingredient_id, ingredient_name, safety_stock_qty FROM dbo.Ingredient ORDER BY ingredient_id"
        )
    ]
    direct = {}
    for product, ingredient, quantity in connection.execute(
        "SELECT product_id, ingredient_id, usage_qty FROM dbo.ProductBom ORDER BY product_id, ingredient_id"
    ):
        direct.setdefault(product, {})[ingredient] = quantity
    combos = {}
    for combo, child, quantity in connection.execute(
        "SELECT combo_product_id, child_product_id, quantity FROM dbo.ComboComponent ORDER BY combo_product_id, child_product_id"
    ):
        combos.setdefault(combo, []).append((child, quantity))

    recipes = {}
    missing = []
    for product, name, kind in products:
        if kind == "SINGLE":
            recipe = direct.get(product, {})
        else:
            recipe = Counter()
            for child, quantity in combos.get(product, []):
                if not direct.get(child):
                    raise ValueError(f"Combo component {child} has no BOM.")
                for ingredient, usage in direct[child].items():
                    recipe[ingredient] += usage * quantity
        if not recipe or any(usage <= 0 for usage in recipe.values()):
            missing.append(name)
        recipes[product] = recipe
    if not products or missing:
        raise ValueError(f"Missing recipes for active products: {missing}")
    return products, ingredients, recipes, combos


def synthetic_history(first, products, ingredients, recipes, combos):
    rng = Random(SEED)
    closing_stock = {iid: max(safety, Decimal(1)) * 4 for iid, _, safety in ingredients}
    calendar, orders, lines, inventory = [], [], [], []
    sold = Counter()
    for offset in range(DAYS):
        day = first + timedelta(days=offset)
        weekend = day.weekday() >= 5
        # Mark the fixed National Day date only. This is a modelling flag,
        # independent of statutory observance or make-up workday schedules.
        holiday = (day.month, day.day) == (10, 1)
        calendar.append((day, weekend, holiday))
        received = {}
        for iid, _, safety in ingredients:
            safety = max(safety, Decimal(1))
            target = safety * rng.choice((4, 5, 6))
            received[iid] = max(Decimal(0), target - closing_stock[iid])
        opening = {iid: closing_stock[iid] + received[iid] for iid in closing_stock}
        remaining = opening.copy()

        for index, (pid, _, kind) in enumerate(products, start=1):
            # Deliberate no-sale fixtures exercise the calendar left join.
            if (offset + index * 7) % (11 + index) == 0 and not holiday:
                demand = 0
            else:
                factor = 1.9 if holiday else 1.35 if weekend else 1.0
                demand = round((max(5, 15 - index) + rng.randint(-3, 4)) * factor)

            for _ in range(demand):
                quantity = rng.choices((1, 2, 3), weights=(7, 2, 1))[0]
                cancelled = rng.random() < 0.06
                if not cancelled and any(
                    remaining[iid] < used * quantity for iid, used in recipes[pid].items()
                ):
                    continue
                order_id = len(orders) + 1
                ordered = datetime.combine(day, time(10)) + timedelta(minutes=rng.randrange(600))
                status = "CANCELLED" if cancelled else rng.choice(("PICKED_UP", "COMPLETED"))
                completed = None if cancelled else ordered + timedelta(minutes=rng.randint(15, 80))
                orders.append((order_id, ordered, completed, status))
                lines.append((order_id, 1, pid, "SELLABLE", quantity))
                if kind == "COMBO":
                    lines.extend(
                        (order_id, line, child, "COMPONENT", count * quantity)
                        for line, (child, count) in enumerate(combos[pid], start=2)
                    )
                if not cancelled:
                    sold[day, pid] += quantity
                    for iid, used in recipes[pid].items():
                        remaining[iid] -= used * quantity

        inventory.extend(
            (day, iid, received[iid], opening[iid], Decimal(0), opening[iid] - remaining[iid], remaining[iid])
            for iid in opening
        )
        closing_stock = remaining
    return calendar, orders, lines, inventory, sold


def load_history(connection, tables):
    existing = {
        row[0] for row in connection.execute("SELECT name FROM sys.tables WHERE schema_id = SCHEMA_ID('dbo')")
    }
    if existing and existing != set(TABLES):
        raise ValueError("Unexpected tables in the Week 15 database. Existing data was preserved.")
    if not existing:
        connection.execute((ROOT / "sql/stage4/week15_history_schema.sql").read_text(encoding="utf-8-sig"))
    else:
        for table in reversed(TABLES):
            connection.execute(f"DELETE FROM dbo.{table}")
    for name, rows in zip(TABLES, tables, strict=True):
        cols = "(product_id,product_name,product_type)" if name == "Product" else ""
        markers = ", ".join("?" for _ in rows[0])
        connection.cursor().executemany(f"INSERT dbo.{name}{cols} VALUES ({markers})", rows)


def history_name(target, catalog_db, requested):
    name = requested if requested is not None else f"{target}_HISTORY"
    if not re.fullmatch(r"KFC_[A-Za-z0-9_]{1,100}", name):
        raise ValueError("Use a KFC_* history name with ASCII letters, digits and underscores")
    if name.casefold() in {target.casefold(), catalog_db.casefold(), "kfc_db", "kfc_demo_v11"}:
        raise ValueError("Choose a history database separate from the catalog and forecast databases")
    return name


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--server", default=r"localhost\MSSQLSERVER2")
    parser.add_argument("--catalog-db", default="KFC_DEMO_V11")
    parser.add_argument("--end-date", type=date.fromisoformat, default=date(2026, 12, 8))
    parser.add_argument("--database", default="KFC_B4_LAB")
    parser.add_argument("--settled", action="store_true", help="Use the catalog database's settled orders")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--history-db", help="Separate simulation database (default: <database>_HISTORY)")
    args = parser.parse_args()
    if not re.fullmatch(r"KFC_B4_[A-Za-z0-9_]{1,32}", args.database):
        parser.error("Choose an isolated KFC_B4_* forecast database")
    try:
        history = history_name(args.database, args.catalog_db, args.history_db)
    except ValueError as exc:
        parser.error(str(exc))
    with closing(connect(args.server, args.database)) as target:
        if not target.execute("SELECT OBJECT_ID('dbo.Stage4DailySales','U')").fetchval():
            parser.error("Deploy the lab with b_stage4_lab.py first")
    target_dir = args.output or ROOT / "result/stage4" / ("b-settled" if args.settled else "dataset")
    if args.settled:
        publish(args.server, args.database, args.catalog_db, args.end_date, target_dir)
        return
    with closing(connect(args.server, args.catalog_db)) as source:
        products, ingredients, recipes, combos = catalog(source)
    start = args.end_date - timedelta(days=DAYS - 1)
    calendar, orders, lines, inventory, sold = synthetic_history(
        start, products, ingredients, recipes, combos
    )
    with closing(connect(args.server, "master", autocommit=True)) as master:
        master.execute(f"IF DB_ID(N'{history}') IS NULL CREATE DATABASE [{history}];")
    with closing(connect(args.server, history)) as db:
        if db.execute("SELECT DB_NAME()").fetchval() != history:
            raise RuntimeError("Database changed unexpectedly.")
        load_history(
            db,
            (
                calendar,
                products,
                [(iid, name) for iid, name, _ in ingredients],
                [(pid, iid, usage) for pid, recipe in recipes.items() for iid, usage in recipe.items()],
                orders,
                lines,
                inventory,
            ),
        )
        inconsistent = db.execute("""
            WITH expected AS (
                SELECT CAST(o.completed_at AS date) AS sale_date, r.ingredient_id,
                       SUM(l.quantity * r.usage_qty) AS consumed_qty
                FROM dbo.SalesOrder o JOIN dbo.SalesOrderItem l ON l.order_id = o.order_id
                JOIN dbo.ProductRecipe r ON r.product_id = l.product_id
                WHERE o.order_status IN ('PICKED_UP','COMPLETED') AND l.item_role = 'SELLABLE'
                GROUP BY CAST(o.completed_at AS date), r.ingredient_id
            )
            SELECT COUNT(*) FROM dbo.InventoryDaily i
            LEFT JOIN expected e ON e.sale_date = i.sale_date AND e.ingredient_id = i.ingredient_id
            LEFT JOIN dbo.InventoryDaily previous ON previous.ingredient_id = i.ingredient_id
                AND previous.sale_date = DATEADD(day, -1, i.sale_date)
            WHERE i.consumed_qty <> COALESCE(e.consumed_qty, 0)
               OR (previous.sale_date IS NOT NULL
                   AND i.opening_on_hand <> previous.closing_on_hand + i.received_qty);
        """).fetchval()
        if inconsistent:
            raise ValueError("Ingredient consumption or opening-stock continuity failed.")
        if not db.execute("SELECT COL_LENGTH('dbo.Product','status')").fetchval():
            db.execute("ALTER TABLE dbo.Product ADD status varchar(10) NOT NULL DEFAULT 'ACTIVE'")
        db.execute("""CREATE OR ALTER VIEW dbo.v_settled_sales_line AS
            SELECT o.completed_at,i.product_id,i.quantity FROM dbo.SalesOrder o
            JOIN dbo.SalesOrderItem i ON i.order_id=o.order_id
            WHERE o.completed_at IS NOT NULL AND o.order_status IN ('PICKED_UP','COMPLETED')
              AND i.item_role='SELLABLE' AND i.quantity>0""")
        db.commit()

    rows = publish(args.server, args.database, history, args.end_date, target_dir, True, sold)
    train = [r for r in rows if r.split == "train"]
    test = [r for r in rows if r.split == "test"]
    by_day = Counter()
    for row in rows:
        by_day[row[0]] += row.sold_qty
    kinds = {
        "weekday": [by_day[day] for day, weekend, holiday in calendar if not weekend and not holiday],
        "weekend": [by_day[day] for day, weekend, holiday in calendar if weekend and not holiday],
        "holiday": [by_day[day] for day, _, holiday in calendar if holiday],
    }
    log = [
        f"Database: {history}",
        f"Seed: {SEED}",
        f"History: {start} through {args.end_date}, {DAYS} days, {len(products)} products",
        f"Source facts: {len(orders)} orders, {len(lines)} items, {len(inventory)} ingredient-days",
        f"Cancelled orders: {sum(order[3] == 'CANCELLED' for order in orders)}",
        f"Zero-sales product-days: {sum(row.sold_qty == 0 for row in rows)}",
        f"Full: {len(rows)} rows; settled units: {sum(by_day.values())}",
        f"Train: {len(train)} rows, {train[0][0]} through {train[-1][0]}",
        f"Test: {len(test)} rows, {test[0][0]} through {test[-1][0]}",
        *(
            f"Average {name} units/day ({len(values)} days): {sum(values) / len(values):.2f}"
            for name, values in kinds.items()
            if values
        ),
        "PASS: 90 consecutive days, unique product-day grid, zero-sales rows and chronological split",
        "PASS: independent sales reconciliation, opening capacity, ingredient consumption and inventory continuity",
    ]
    (target_dir / "quality_checks.txt").write_text("\n".join(log) + "\n", encoding="utf-8")
    print("\n".join(log))


if __name__ == "__main__":
    main()
