"""Check the three week-15 exports against settled sales in a local test database."""

import argparse
import csv
import re
from collections import defaultdict
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path

import pyodbc


def read_export(path, columns):
    rows = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        header = reader.fieldnames or []
        if len(set(header)) != len(header) or not set(columns) <= set(header):
            raise ValueError(f"{path}: expected unique headers including {columns}")
        for row in reader:
            if None in row or None in row.values():
                raise ValueError(f"{path}:{reader.line_num}: wrong number of fields")
            product, day, units = (row[name] for name in columns)
            key = int(product), date.fromisoformat(day)
            if key in rows:
                raise ValueError(f"{path}:{reader.line_num}: duplicate {key}")
            qty = int(units)
            if qty < 0:
                raise ValueError(f"{path}:{reader.line_num}: negative sold quantity")
            rows[key] = qty
    if not rows:
        raise ValueError(f"{path}: empty export")
    return rows


def settled_sales(start, end, *, database="KFC_DB"):
    if not re.fullmatch(r"KFC_[A-Za-z0-9_]{1,100}", database):
        raise ValueError("expected a local KFC_* database name")
    connection = (
        r"DRIVER={ODBC Driver 18 for SQL Server};SERVER=.\SQLEXPRESS;"
        f"DATABASE={database};Trusted_Connection=Yes;TrustServerCertificate=Yes;"
    )
    with closing(pyodbc.connect(connection, timeout=5, autocommit=True)) as db:
        rows = db.execute("""
            SELECT s.product_id, CAST(s.completed_at AS date), SUM(CONVERT(bigint, s.quantity))
            FROM dbo.v_settled_sales_line AS s
            JOIN dbo.Product AS p ON p.product_id = s.product_id
            WHERE p.status = 'ACTIVE' AND s.completed_at < ?
            GROUP BY s.product_id, CAST(s.completed_at AS date)
        """, end)
        history = {(product, day): qty for product, day, qty in rows}
        return {key: qty for key, qty in history.items() if key[1] >= start}, {
            product for product, _ in history
        }


def check_exports(full, train, test, start, holidays, sales, eligible):
    days = {start + timedelta(days=i) for i in range(90)}
    products = {product for product, _ in full}
    if products != eligible:
        raise ValueError(f"product scope differs: missing={eligible - products}, extra={products - eligible}")
    if len(full) != len(products) * 90 or {day for _, day in full} != days:
        raise ValueError("expected every product on all 90 dates")
    if max(day for _, day in train) >= min(day for _, day in test):
        raise ValueError("training must precede testing across all products")
    if train | test != full:
        raise ValueError("train/test keys or quantities differ from full export")
    for key in sorted(full.keys() | sales.keys()):
        if full.get(key) != sales.get(key, 0):
            raise ValueError(f"{key}: export={full.get(key)}, database={sales.get(key, 0)}")

    daily = defaultdict(int)
    for (_, day), qty in full.items():
        daily[day] += qty
    groups = defaultdict(list)
    for day in sorted(days):
        if day in holidays:
            group = "holiday"
        elif day.weekday() >= 5:
            group = "weekend"
        else:
            group = "weekday"
        groups[group].append(daily[day])
    print(f"products={len(products)} rows={len(full)} train={len(train)} test={len(test)} "
          f"sold={sum(full.values())} zero_rows={sum(q == 0 for q in full.values())}")
    for group in ("weekday", "weekend", "holiday"):
        values = groups[group]
        if not values:
            raise ValueError(f"no dates for {group} in the supplied calendar")
        print(f"{group}: days={len(values)} mean_units={sum(values) / len(values):.3f}")
    print("RESULT: pass=3 fail=0")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("full", "train", "test"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--database", default="KFC_DB", help="source with settled sales, not the forecast snapshot")
    parser.add_argument("--start", type=date.fromisoformat, required=True)
    parser.add_argument("--holiday", action="append", type=date.fromisoformat, required=True)
    parser.add_argument("--columns", nargs=3, default=["product_id", "sale_date", "sold_qty"])
    args = parser.parse_args()
    try:
        exports = [read_export(path, args.columns) for path in (args.full, args.train, args.test)]
        sales, eligible = settled_sales(args.start, args.start + timedelta(days=90), database=args.database)
        check_exports(*exports, args.start, set(args.holiday), sales, eligible)
    except (OSError, csv.Error, ValueError, pyodbc.Error) as error:
        parser.exit(1, f"FAIL: {error}\n")


if __name__ == "__main__":
    main()
