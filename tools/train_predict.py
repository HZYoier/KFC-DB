"""Stage-4 per-product next-day sales prediction (member A).

The model is ordinary least squares implemented with the standard library, so
it does not require scikit-learn/numpy. It reads the daily sales table or a CSV,
trains one model per product using only earlier dates, evaluates on the last
testing dates, predicts the next day and produces C's writeback JSON.

Examples (from the repository root):

    # local CSV smoke test / no database write
    python tools/train_predict.py --csv result/stage4/dataset/full.csv \
        --prediction-date 2026-12-16 --out result/stage4/prediction/test.json

    # read B's database table and call C's sp_write_prediction
    python tools/train_predict.py --server localhost --write

The JSON output records each next-day model value, per-product coefficients (or
the mean fallback), aggregate test MAE/RMSE, and the chronological test rows
with actual_qty, predicted_raw and non-negative predicted_qty. Negative raw
values are preserved; predicted_qty floors them at zero and rounded_qty applies
ceiling only after suppressing floating noise near an integer.

The database write uses C's `dbo.sp_write_prediction` contract in
docs/stage4/c-prediction-writeback.md. With `--write`, a training/prediction
failure after rows were loaded also calls that entry with expected_count=0,
NULL results and a sanitized non-empty failure_reason, so the FAILED run is
retrievable; the command still exits 1. A database-side writeback rejection is
already recorded by the procedure and is not registered a second time. A
connection failure before rows/metadata exist cannot be written to that same
database and is reported on stdout only. The script never stores DB passwords
or API keys; set KFC_STAGE4_DB_USER / KFC_STAGE4_DB_PASSWORD in the environment
when the prediction_writer login is not a trusted connection.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import re
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, ROUND_CEILING, ROUND_HALF_EVEN
from pathlib import Path
from typing import Iterable

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TABLE = "dbo.Stage4DailySales"
FEATURE_NAMES = ["intercept", "weekday", "weekend", "holiday", "lag1", "lag2", "lag3", "avg7"]
# prediction_result.raw_qty is DECIMAL(19,9). Quantize locally to the same scale
# so the value checked here is exactly what the procedure stores.
RAW_QUANTUM = Decimal("0.000000001")
MAX_ABS_RAW = Decimal("9999999999.999999999")
# A float prediction 1.000000008 is numerical noise around one item, not a
# request for a second item. Snap only a tiny relative neighbourhood of an
# integer before CEILING, capped at 0.001 item; genuine fractions (1.2 -> 2)
# stay intact.
INTEGER_SNAP_REL_TOLERANCE = 1e-6
INTEGER_SNAP_MAX_TOLERANCE = 1e-3


class PredictionError(RuntimeError):
    pass


@dataclass(frozen=True)
class DailyRow:
    product_id: int
    sale_date: date
    sold_qty: int
    is_holiday: bool = False


@dataclass
class Model:
    model_name: str
    coefficients: list[float] | None = None
    fallback: float = 0.0

    def predict(self, features: list[float]) -> float:
        if self.coefficients is None:
            return self.fallback
        return sum(c * x for c, x in zip(self.coefficients, features))


def _parse_bool(value) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "t", "yes", "y"}


def normalize_raw(value: float) -> float:
    """Return the finite model value at DECIMAL(19,9) scale without sign clipping.

    Negative values remain negative in raw_qty; only derived predicted_qty is
    floored at zero. Positive values within a relative 1e-6 neighbourhood of an
    integer (capped at 0.001 item) are snapped to that integer to suppress
    Gaussian-elimination noise.
    """
    value = float(value)
    if not math.isfinite(value):
        raise PredictionError("模型预测值不是有限数值")
    if abs(value) > float(MAX_ABS_RAW):
        raise PredictionError("模型预测值超出 prediction_result.raw_qty 的 DECIMAL(19,9) 范围")
    if value > 0:
        nearest = round(value)
        tolerance = min(INTEGER_SNAP_MAX_TOLERANCE,
                        INTEGER_SNAP_REL_TOLERANCE * max(1.0, abs(value)))
        if abs(value - nearest) <= tolerance and nearest <= float(MAX_ABS_RAW):
            value = float(nearest)
    quantized = Decimal(str(value)).quantize(RAW_QUANTUM, rounding=ROUND_HALF_EVEN)
    if abs(quantized) > MAX_ABS_RAW:
        raise PredictionError("模型预测值超出 prediction_result.raw_qty 的 DECIMAL(19,9) 范围")
    return 0.0 if quantized == 0 else float(quantized)


def derived_quantities(raw_qty: float) -> tuple[float, int]:
    """Distinguish raw_qty, non-negative predicted_qty, and ceiling rounded_qty."""
    predicted_qty = max(0.0, raw_qty)
    rounded_qty = int(Decimal(str(predicted_qty)).to_integral_value(rounding=ROUND_CEILING))
    return predicted_qty, rounded_qty


def model_details(model: Model) -> dict:
    if model.coefficients is None:
        return {"coefficients": None, "fallback_mean": normalize_raw(model.fallback)}
    return {
        "coefficients": {name: value for name, value in zip(FEATURE_NAMES, model.coefficients)},
        "fallback_mean": None,
    }


def read_csv(path: Path, holiday_dates: set[date]) -> list[DailyRow]:
    rows: list[DailyRow] = []
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        required = {"product_id", "sale_date", "sold_qty"}
        if not reader.fieldnames or not required <= set(reader.fieldnames):
            raise PredictionError(f"{path}: 需要列 {sorted(required)}")
        for line_no, row in enumerate(reader, 2):
            try:
                product_id = int(row["product_id"])
                sale_date = date.fromisoformat(row["sale_date"])
                sold_qty = int(row["sold_qty"])
            except (TypeError, ValueError) as exc:
                raise PredictionError(f"{path}:{line_no}: 非法行: {exc}") from None
            if sold_qty < 0:
                raise PredictionError(f"{path}:{line_no}: sold_qty 不能为负")
            holiday = _parse_bool(row.get("is_holiday", "")) or sale_date in holiday_dates
            rows.append(DailyRow(product_id, sale_date, sold_qty, holiday))
    if not rows:
        raise PredictionError(f"{path}: 没有数据行")
    return rows


def _quote_table(name: str) -> str:
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)?", name):
        raise PredictionError(f"非法表名: {name!r}")
    return name


def _connect(args: argparse.Namespace):
    try:
        import pyodbc
    except ImportError as exc:
        raise PredictionError("缺少 pyodbc，无法读取数据库") from exc
    parts = [
        "DRIVER={ODBC Driver 18 for SQL Server}",
        f"SERVER={args.server}",
        f"DATABASE={args.database}",
        "Encrypt=yes",
        "TrustServerCertificate=yes",
    ]
    user = args.user or os.environ.get("KFC_STAGE4_DB_USER", "")
    password = args.password or os.environ.get("KFC_STAGE4_DB_PASSWORD", "")
    if user:
        parts += [f"UID={user}", f"PWD={password}", "Trusted_Connection=no"]
    else:
        parts.append("Trusted_Connection=yes")
    return pyodbc.connect(";".join(parts) + ";", autocommit=True)


def read_database(args: argparse.Namespace, holiday_dates: set[date]) -> tuple[list[DailyRow], str | None]:
    table = _quote_table(args.sales_table)
    with closing(_connect(args)) as conn:
        cur = conn.cursor()
        try:
            cur.execute(f"SELECT TOP 0 * FROM {table}")
        except Exception as exc:
            raise PredictionError(f"无法读取 {table}: {exc}") from None
        columns = {c[0].lower(): c[0] for c in cur.description}
        for required in ("product_id", "sale_date", "sold_qty"):
            if required not in columns:
                raise PredictionError(f"{table} 缺少 {required} 列")
        holiday_expr = columns.get("is_holiday", "NULL")
        version_expr = columns.get("dataset_version", "NULL")
        cur.execute(
            f"SELECT product_id, CAST(sale_date AS date), sold_qty, "
            f"ISNULL({holiday_expr}, 0), {version_expr} "
            f"FROM {table} ORDER BY product_id, sale_date"
        )
        rows: list[DailyRow] = []
        version = None
        for product_id, sale_date, sold_qty, is_holiday, dataset_version in cur.fetchall():
            row = DailyRow(int(product_id), sale_date, int(sold_qty),
                           _parse_bool(is_holiday) or sale_date in holiday_dates)
            rows.append(row)
            version = version or dataset_version
    if not rows:
        raise PredictionError(f"{table}: 没有数据行")
    return rows, version


class closing:
    """Small contextlib.closing clone to keep imports minimal."""

    def __init__(self, thing):
        self.thing = thing

    def __enter__(self):
        return self.thing

    def __exit__(self, *exc):
        self.thing.close()
        return False


def build_feature_map(rows: Iterable[DailyRow], holidays: set[date]):
    by_product: dict[int, dict[date, DailyRow]] = {}
    for row in rows:
        by_product.setdefault(row.product_id, {})[row.sale_date] = row

    def features(product_id: int, day: date) -> list[float]:
        history = by_product.get(product_id, {})
        def qty(offset: int) -> float:
            item = history.get(day - timedelta(days=offset))
            return float(item.sold_qty) if item else 0.0
        previous = [qty(i) for i in range(1, 8)]
        avg7 = sum(previous) / 7.0 if history else 0.0
        holiday = 1.0 if day in holidays or (day in history and history[day].is_holiday) else 0.0
        return [
            1.0,
            float(day.weekday()) / 6.0,
            1.0 if day.weekday() >= 5 else 0.0,
            holiday,
            qty(1), qty(2), qty(3),
            avg7,
        ]

    return by_product, features


def solve_linear(matrix: list[list[float]], vector: list[float]) -> list[float] | None:
    """Gaussian elimination with partial pivoting for small normal equations."""
    n = len(vector)
    a = [row[:] + [vector[i]] for i, row in enumerate(matrix)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(a[r][col]))
        if abs(a[pivot][col]) < 1e-9:
            return None
        a[col], a[pivot] = a[pivot], a[col]
        divisor = a[col][col]
        for j in range(col, n + 1):
            a[col][j] /= divisor
        for r in range(n):
            if r == col:
                continue
            factor = a[r][col]
            if factor:
                for j in range(col, n + 1):
                    a[r][j] -= factor * a[col][j]
    return [a[i][n] for i in range(n)]


def fit_model(samples: list[tuple[list[float], float]]) -> Model:
    if len(samples) < 4:
        return Model("mean", None, sum(y for _, y in samples) / len(samples) if samples else 0.0)
    n = len(FEATURE_NAMES)
    xtx = [[0.0] * n for _ in range(n)]
    xty = [0.0] * n
    for x, y in samples:
        for i in range(n):
            xty[i] += x[i] * y
            for j in range(n):
                xtx[i][j] += x[i] * x[j]
    # A tiny diagonal stabilizer keeps an all-zero holiday column or a short
    # history solvable; the result is still a linear model over the features.
    for i in range(n):
        xtx[i][i] += 1e-6
    coeffs = solve_linear(xtx, xty)
    if coeffs is None or any(not math.isfinite(c) for c in coeffs):
        return Model("mean", None, sum(y for _, y in samples) / len(samples))
    return Model("LinearRegression", coeffs)


def train_and_predict(rows: list[DailyRow], test_days: int, prediction_date: date,
                      holidays: set[date]) -> dict:
    by_product, features = build_feature_map(rows, holidays)
    all_dates = sorted({r.sale_date for r in rows})
    if len(all_dates) < 6:
        raise PredictionError("历史日期不足，至少需要 6 天数据")
    test_days = max(1, min(test_days, len(all_dates) - 5))
    test_start = all_dates[-test_days]
    train_end = test_start - timedelta(days=1)
    if prediction_date <= train_end:
        raise PredictionError("预测日期必须晚于训练结束日")

    predictions = []
    evaluations = []
    for product_id in sorted(by_product):
        history = by_product[product_id]
        if max(history) >= prediction_date:
            raise PredictionError(f"商品 {product_id} 含预测日之后的数据")
        train_samples = [
            (features(product_id, day), float(row.sold_qty))
            for day, row in sorted(history.items()) if day <= train_end
        ]
        test_rows = [(date_, row) for date_, row in sorted(history.items()) if date_ >= test_start]
        if not train_samples:
            raise PredictionError(f"商品 {product_id} 没有训练数据")
        model = fit_model(train_samples)
        details = model_details(model)
        test_predictions = []
        y_hat = []
        y_true = []
        for date_, row in test_rows:
            predicted_raw = normalize_raw(model.predict(features(product_id, date_)))
            predicted_qty, _ = derived_quantities(predicted_raw)
            y_hat.append(predicted_qty)
            y_true.append(float(row.sold_qty))
            test_predictions.append({
                "sale_date": date_.isoformat(),
                "actual_qty": int(row.sold_qty),
                "predicted_raw": predicted_raw,
                "predicted_qty": predicted_qty,
            })
        if y_true:
            mae = sum(abs(a - b) for a, b in zip(y_true, y_hat)) / len(y_true)
            rmse = math.sqrt(sum((a - b) ** 2 for a, b in zip(y_true, y_hat)) / len(y_true))
        else:
            mae = rmse = 0.0
        raw = normalize_raw(model.predict(features(product_id, prediction_date)))
        predicted_qty, rounded_qty = derived_quantities(raw)
        predictions.append({
            "product_id": product_id,
            "raw_qty": raw,
            "predicted_qty": predicted_qty,
            "rounded_qty": rounded_qty,
            "model": model.model_name,
            **details,
        })
        evaluations.append({
            "product_id": product_id, "model": model.model_name,
            "train_rows": len(train_samples), "test_rows": len(test_rows),
            "mae": round(mae, 6), "rmse": round(rmse, 6),
            "test_predictions": test_predictions,
            **details,
        })

    return {
        "prediction_date": prediction_date.isoformat(),
        "train_start": all_dates[0].isoformat(),
        "train_end": train_end.isoformat(),
        "test_start": test_start.isoformat(),
        "results": predictions,
        "evaluation": evaluations,
    }


def write_prediction(args: argparse.Namespace, payload: dict, results_json: str | None,
                     failure_reason: str | None = None) -> None:
    """Call C's single writeback entry; failures pass 0 rows and a reason."""
    failed = failure_reason is not None
    with closing(_connect(args)) as conn:
        cur = conn.cursor()
        params = [
            payload["prediction_date"], payload["train_start"], payload["train_end"],
            payload["dataset_version"], payload["model_name"], payload["model_version"],
            0 if failed else len(payload["results"]),
            None if failed else results_json, failure_reason,
        ]
        try:
            cur.execute(
                "EXEC dbo.sp_write_prediction ?, ?, ?, ?, ?, ?, ?, ?, ?;", params
            )
            row = cur.fetchone()
            if row is None:
                raise PredictionError("sp_write_prediction 没有返回运行记录")
            print(f"writeback run_id={row[0]} status={row[1]} failure_reason={row[2]}")
        except Exception as exc:
            raise PredictionError(f"写回失败: {exc}") from None


def failure_reason_text(exc: Exception, args: argparse.Namespace) -> str:
    """Sanitize a training error for prediction_run.failure_reason (<= 2048 chars)."""
    text = f"{type(exc).__name__}: {exc}"
    secrets = [getattr(args, "password", ""), os.environ.get("KFC_STAGE4_DB_PASSWORD", "")]
    for secret in secrets:
        if secret:
            text = text.replace(secret, "***")
    text = re.sub(r"(?i)\b(pwd|password)\s*=\s*[^;\s]+", r"\1=***", text)
    text = re.sub(r"\s+", " ", text).strip()
    return (text or "Prediction failed before producing a result.")[:2048]


def register_failure(args: argparse.Namespace, rows: list[DailyRow] | None, dataset_version: str | None,
                     prediction_date: date | None, reason: str) -> None:
    """Persist a FAILED run when input rows were loaded and metadata is known.

    A connection/read failure before any rows or dates are available cannot be
    registered through this same database entry; that pre-call failure is only
    printed. A failure from sp_write_prediction itself is not logged twice:
    C's procedure already records FAILED before rethrowing.
    """
    if not args.write:
        return
    if rows is None or dataset_version is None or prediction_date is None:
        print("WARN: 运行元数据尚未确定，本次前置读取/参数失败未调用失败写回", flush=True)
        return
    observed = [row.sale_date for row in rows]
    failed_payload = {
        "prediction_date": prediction_date.isoformat(),
        # No model was fitted. For a FAILED run these are the observed history
        # bounds retained for diagnosis, not fabricated SUCCESS train bounds.
        "train_start": min(observed).isoformat(),
        "train_end": max(observed).isoformat(),
        "dataset_version": dataset_version,
        "model_name": args.model_name,
        "model_version": args.model_version,
        "results": [],
    }
    try:
        write_prediction(args, failed_payload, None, failure_reason=reason)
    except PredictionError as exc:
        print(f"ERROR: 失败运行登记未完成: {exc}", flush=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--server", default=os.environ.get("KFC_DB_SERVER", "localhost"))
    parser.add_argument("--database", default=os.environ.get("KFC_DB_NAME", "KFC_DB"))
    parser.add_argument("--user", default="")
    parser.add_argument("--password", default="")
    parser.add_argument("--sales-table", default=DEFAULT_TABLE)
    parser.add_argument("--csv", type=Path, default=None)
    parser.add_argument("--test-days", type=int, default=20)
    parser.add_argument("--prediction-date", type=date.fromisoformat, default=None)
    parser.add_argument("--holiday", action="append", type=date.fromisoformat, default=[])
    parser.add_argument("--dataset-version", default="")
    parser.add_argument("--model-name", default="LinearRegression")
    parser.add_argument("--model-version", default="1")
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--write", action="store_true", help="调用 C 的 sp_write_prediction 写回数据库")
    args = parser.parse_args()

    rows: list[DailyRow] | None = None
    dataset_version: str | None = None
    prediction_date: date | None = None
    try:
        if args.csv:
            rows = read_csv(args.csv, set(args.holiday))
            dataset_version = args.dataset_version or "csv"
        else:
            rows, version = read_database(args, set(args.holiday))
            dataset_version = args.dataset_version or version or "stage4-daily"
        max_date = max(r.sale_date for r in rows)
        prediction_date = args.prediction_date or (max_date + timedelta(days=1))
        result = train_and_predict(rows, args.test_days, prediction_date, set(args.holiday))
        result["dataset_version"] = dataset_version
        result["model_name"] = args.model_name
        result["model_version"] = args.model_version
        out = args.out or (ROOT / "result" / "stage4" / "prediction" /
                           f"predictions-{prediction_date.isoformat()}.json")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                       encoding="utf-8")
        results_json = json.dumps(
            [{"product_id": p["product_id"], "raw_qty": p["raw_qty"]} for p in result["results"]],
            ensure_ascii=False, separators=(",", ":"), allow_nan=False,
        )
    except Exception as exc:
        reason = failure_reason_text(exc, args)
        print(f"ERROR: {reason}", flush=True)
        register_failure(args, rows, dataset_version, prediction_date, reason)
        return 1

    if args.write:
        try:
            write_prediction(args, result, results_json)
        except PredictionError as exc:
            # The procedure records FAILED for its own validation/database
            # errors before rethrowing; connection loss is recorded by caller.
            print(f"ERROR: {exc}", flush=True)
            return 1
    print(f"prediction_date={prediction_date} products={len(result['results'])} out={out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
