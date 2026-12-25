"""Manager dashboard. Keep archived evidence separate from a configured live lab."""

import csv
import json
import os
from collections import Counter
from pathlib import Path

from app.common.db import query_procedure_sets


def snapshot(credentials):
    if os.environ.get("KFC_FORECAST_SOURCE") == "sql":
        return "SQL Server · 预测实验库", query_procedure_sets(
            credentials, "sp_manager_forecast"
        )

    root = Path(__file__).resolve().parents[2] / "result/stage4/dataset"

    def read(filename):
        with (root / filename).open(encoding="utf-8-sig", newline="") as file:
            return list(csv.DictReader(file))

    model = json.loads((root / "b-model.json").read_text(encoding="utf-8"))
    rows, usage = read("full.csv"), read("b-trace.csv")
    if {r["dataset_version"] for r in rows + usage} != {model["dataset_version"]}:
        raise ValueError("Inconsistent archive")
    names = {int(r["product_id"]): r["product_name"] for r in rows}
    products = [dict(r, product_name=names[r["product_id"]]) for r in model["results"]]
    items = {r["ingredient_id"]: r for r in usage}
    for row in items.values():
        row["ingredient_name"] = "原料 #" + row["ingredient_id"]
    batch = dict(model, run_id=usage[0]["run_id"], status="SUCCESS")
    return "离线归档 · 非门店实时数据", [
        [batch],
        rows,
        products,
        list(items.values()),
        usage,
        [],
    ]


_FEEDBACK_HINTS = {
    "No successful prediction for requested date.": "该日期没有成功预测，未入库。",
    "Incomplete or mixed prediction batch.": "预测批次不完整或混用了不同批次，未入库。",
    "Prediction already received.": "该批次已经收货，已阻止重复入库。",
    "B lab: injected after receipt, before commit": "模拟收货后提交失败，采购与库存变更已回滚。",
}


def dashboard(credentials, selected):
    source, (runs, history, products, stock, usage, events) = snapshot(credentials)
    batch = next((r for r in runs if r["status"] == "SUCCESS"), None)
    if not batch or not products:
        return {"source": source, "runs": runs, "batch": None}
    names = {str(p["product_id"]): p["product_name"] for p in products}
    invalid_product = bool(selected and selected not in names)
    selected = selected if selected in names else ""
    totals = Counter()
    for row in history:
        if not selected or selected == str(row["product_id"]):
            totals[str(row["sale_date"])] += int(row["sold_qty"])
    peak = max(totals.values(), default=0)
    points = [
        {
            "day": day,
            "qty": qty,
            "x": round(i * 900 / max(1, len(totals) - 1), 2),
            "y": round(178 - 160 * qty / max(1, peak), 2),
        }
        for i, (day, qty) in enumerate(sorted(totals.items()))
    ]
    for item in stock:
        item["parts"] = [
            (names[str(r["product_id"])], r["contribution"])
            for r in usage
            if r["ingredient_id"] == item["ingredient_id"]
        ]
    return {
        "source": source,
        "runs": runs,
        "batch": batch,
        "products": products,
        "stock": stock,
        "invalid_product": invalid_product,
        "events": [
            dict(e, reason=_FEEDBACK_HINTS.get(e["reason"], "补货失败，请核对批次和库存流水。"))
            if e["status"] == "FAILED" else e for e in events
        ],
        "points": points,
        "peak": peak,
        "selected": selected,
        "names": names,
        "total": sum(totals.values()),
        "forecast": sum(
            p["rounded_qty"]
            for p in products
            if not selected or selected == str(p["product_id"])
        ),
        "count": sum(float(i["suggested_qty"]) > 0 for i in stock),
        "maximum": max(1, max(p["rounded_qty"] for p in products)),
    }
