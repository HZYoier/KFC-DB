"""Build the teaching v2.0 submission folder from the repository.

Usage:
    python tools/build_stage3_submission.py
    python tools/build_stage3_submission.py --output D:/KFC-DB-stage3

The script copies/merges the tracked stage-3 sources and evidence into the
filenames requested by the course. It does not read .demo/ or any password file.
"""

from __future__ import annotations

import argparse
import re
import shutil
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STAGE_SQL = ROOT / "sql" / "stage3"
RESULT = ROOT / "result" / "stage3"
DOCS = ROOT / "docs" / "stage3"


def copy_file(src: Path, dst: Path) -> None:
    if not src.is_file():
        raise FileNotFoundError(src)
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)


def merge(dst: Path, sources: list[Path]) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    with dst.open("w", encoding="utf-8", newline="\r\n") as out:
        out.write("-- Generated from the repository stage-3 scripts.\n")
        out.write("-- Each source keeps its own batches; run against a v1.0/v1.1 database as documented.\n\n")
        for src in sources:
            if not src.is_file():
                raise FileNotFoundError(src)
            out.write(f"-- ===== {src.relative_to(ROOT).as_posix()} =====\n")
            out.write(src.read_text(encoding="utf-8"))
            if not src.read_text(encoding="utf-8").rstrip().endswith("GO"):
                out.write("\nGO\n")
            out.write("\n")


def extract_functions(dst: Path, sources: list[Path]) -> None:
    pattern = re.compile(r"(?ms)^CREATE FUNCTION\b.*?^\s*GO\s*$")
    dst.parent.mkdir(parents=True, exist_ok=True)
    with dst.open("w", encoding="utf-8", newline="\r\n") as out:
        out.write("-- Function-only extract from 21a/21c; the full source files remain authoritative.\n")
        out.write("USE KFC_DB;\nGO\nSET ANSI_NULLS ON;\nSET QUOTED_IDENTIFIER ON;\nGO\n\n")
        for src in sources:
            text = src.read_text(encoding="utf-8")
            for match in pattern.finditer(text):
                out.write(f"-- from {src.name}\n{match.group(0).rstrip()}\n\n")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=Path.home() / "Desktop" / "KFC-DB-stage3-submission")
    parser.add_argument("--no-zip", action="store_true")
    args = parser.parse_args()
    out = args.output.resolve()
    if out.exists():
        shutil.rmtree(out)
    (out / "code").mkdir(parents=True)
    (out / "result").mkdir(parents=True)
    (out / "report").mkdir(parents=True)

    copy_file(ROOT / "README.md", out / "README.md")

    merge(out / "code" / "procedure.sql", [STAGE_SQL / "21a_master_programmability.sql", STAGE_SQL / "21b_order_programmability.sql", STAGE_SQL / "21c_inventory_programmability.sql"])
    extract_functions(out / "code" / "function.sql", [STAGE_SQL / "21a_master_programmability.sql", STAGE_SQL / "21c_inventory_programmability.sql"])
    merge(out / "code" / "trigger.sql", [STAGE_SQL / "22b_order_triggers.sql", STAGE_SQL / "22c_inventory_triggers.sql"])
    merge(out / "code" / "window_query.sql", [STAGE_SQL / "23a_window_queries.sql", STAGE_SQL / "23b_window_queries.sql"])
    copy_file(STAGE_SQL / "24b_recursive_query.sql", out / "code" / "recursive_query.sql")
    copy_file(STAGE_SQL / "25b_tx_order_completion.sql", out / "code" / "order_transaction.sql")
    copy_file(STAGE_SQL / "25c_tx_replenishment_receipt.sql", out / "code" / "restock_transaction.sql")
    for name in ("26a_isolation_experiment.sql", "26b_order_concurrency.sql", "26c_lock_deadlock_experiment.sql"):
        copy_file(STAGE_SQL / name, out / "code" / name)
    for name in ("20_schema_v1_1.sql", "27_permissions.sql", "run_stage3.sql", "verify_stage3.sql"):
        copy_file(STAGE_SQL / name, out / "code" / name)
    for src in sorted(STAGE_SQL.glob("*.sql")):
        copy_file(src, out / "code" / src.name)

    for src in sorted(RESULT.glob("*.txt")):
        copy_file(src, out / "result" / src.name)
    copy_file(RESULT / "README.md", out / "result" / "README.md")
    for src in sorted(RESULT.glob("*.md")):
        copy_file(src, out / "result" / src.name)
    for image_dir in ("a-stage3-ui", "b-report-draft-2026-12-02", "c-stage3-ui"):
        if (RESULT / image_dir).is_dir():
            shutil.copytree(RESULT / image_dir, out / "result" / image_dir)

    def copy_report(src: Path, name: str, replacements: list[tuple[str, str]]) -> None:
        text = src.read_text(encoding="utf-8")
        for old, new in replacements:
            text = text.replace(old, new)
        (out / "report" / name).write_text(text, encoding="utf-8")

    copy_report(DOCS / "reports" / "a-stage3-report.md", "a-stage3-report.md", [
        ("../../../result/stage3/", "../result/"),
        ("../test-report.md", "test-report.md"),
        ("../submission-manifest.md", "submission-manifest.md"),
        ("../../AI使用记录.md", "../AI使用记录.md"),
    ])
    copy_report(DOCS / "reports" / "b-stage3-report.md", "b-stage3-report.md", [
        ("../../../result/stage3/", "../result/"),
        ("../../../sql/stage3/", "../code/"),
    ])
    copy_report(DOCS / "reports" / "c-stage3-report.md", "c-stage3-report.md", [
        ("../../../result/stage3/", "../result/"),
        ("../../../sql/stage3/", "../code/"),
        ("../test-report.md", "test-report.md"),
        ("../concurrency.md", "concurrency.md"),
        ("../../库存权限数据字典.md", "../库存权限数据字典.md"),
    ])
    copy_report(DOCS / "reports" / "阶段报告.md", "阶段报告.md", [
        ("../../../result/stage3/", "../result/"),
        ("../test-report.md", "test-report.md"),
        ("../team-division.md", "team-division.md"),
        ("../submission-manifest.md", "submission-manifest.md"),
        ("../../AI使用记录.md", "../AI使用记录.md"),
    ])
    copy_file(ROOT / "docs" / "AI使用记录.md", out / "AI使用记录.md")
    copy_file(ROOT / "docs" / "库存权限数据字典.md", out / "库存权限数据字典.md")
    for name in ("team-division.md", "test-report.md", "submission-manifest.md", "concurrency.md"):
        copy_file(DOCS / name, out / "report" / name)

    (out / "SUBMISSION-README.md").write_text(
        "# 第三阶段提交包\n\n"
        "本目录由 `tools/build_stage3_submission.py` 生成。\n\n"
        "- `README.md`：仓库总 README。\n"
        "- `code/procedure.sql`：21a/21b/21c 合并；`function.sql` 是函数提取。\n"
        "- `code/` 下另有触发器、窗口、递归、两个事务、并发脚本和迁移/验收入口。\n"
        "- `result/`：stage3 原始 `*.txt` 证据与索引。\n"
        "- `report/`：A/C 成员报告、组级报告、测试汇总、分工和提交清单。\n\n"
        "教学版本 v2.0 对应本仓 `SchemaVersion('v1.1')`。本包不含 `.demo/`、`.env` 或口令。\n",
        encoding="utf-8",
    )

    if not args.no_zip:
        zip_path = out.with_suffix(".zip")
        if zip_path.exists():
            zip_path.unlink()
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for path in out.rglob("*"):
                if path.is_file():
                    zf.write(path, path.relative_to(out.parent))
        print(zip_path)
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
