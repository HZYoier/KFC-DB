"""Build the teaching v3.0 final submission from files tracked by Git.

Usage (from anywhere; output must not exist):
    python tools/build_stage4_submission.py --output D:/KFC-DB-stage4-submission

The package is a complete project snapshot plus course-named aliases:
  code/    merged stage-3 files, all stage-4 SQL/tools/tests, application source
  report/  group report, team division, individual summaries, handoff notes
  AI使用记录.md, README.md, result/, docs/, sql/, tests/, tools/, app/ ...

Only `git ls-files` is read; ignored/untracked .env files, task lists, backups
and desktop documents are never copied. Nothing is deleted or overwritten: an
existing output directory or zip is an error. The script never reads a key.
"""

from __future__ import annotations

import argparse
import posixpath
import re
import shutil
import subprocess
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STAGE3_SQL = ROOT / "sql" / "stage3"
STAGE4_SQL = ROOT / "sql" / "stage4"
DOCS = ROOT / "docs" / "stage4"
FORBIDDEN_PARTS = {".git", ".venv", ".demo", "__pycache__"}
FORBIDDEN_NAMES = {".env", ".env.stage4", "docs/成员A任务清单.md"}


def copy_file(src: Path, dst: Path) -> None:
    if not src.is_file():
        raise FileNotFoundError(src)
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)


def merge(dst: Path, sources: list[Path], title: str) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    with dst.open("w", encoding="utf-8", newline="\r\n") as out:
        out.write(f"-- {title}\n")
        out.write("-- Generated from repository source files; the originals remain authoritative.\n\n")
        for src in sources:
            if not src.is_file():
                raise FileNotFoundError(src)
            text = src.read_text(encoding="utf-8")
            out.write(f"-- ===== {src.relative_to(ROOT).as_posix()} =====\n")
            out.write(text)
            if not text.rstrip().endswith("GO"):
                out.write("\nGO\n")
            out.write("\n")


def extract_functions(dst: Path, sources: list[Path]) -> None:
    pattern = re.compile(r"(?ms)^CREATE FUNCTION\b.*?^\s*GO\s*$")
    dst.parent.mkdir(parents=True, exist_ok=True)
    with dst.open("w", encoding="utf-8", newline="\r\n") as out:
        out.write("-- Function-only extract from stage-3 21a/21c; full source files remain authoritative.\n")
        out.write("USE KFC_DB;\nGO\nSET ANSI_NULLS ON;\nSET QUOTED_IDENTIFIER ON;\nGO\n\n")
        for src in sources:
            text = src.read_text(encoding="utf-8")
            for match in pattern.finditer(text):
                out.write(f"-- from {src.name}\n{match.group(0).rstrip()}\n\n")


def tracked_files() -> list[str]:
    raw = subprocess.check_output(["git", "-C", str(ROOT), "ls-files", "-z"])
    paths = [p for p in raw.decode("utf-8").split("\0") if p]
    if not paths:
        raise RuntimeError("git ls-files returned no tracked files")
    for rel in paths:
        parts = set(Path(rel).parts)
        if parts & FORBIDDEN_PARTS or rel in FORBIDDEN_NAMES or rel.endswith((".docx", ".bak", ".pyc")):
            raise RuntimeError(f"refusing to package sensitive/ignored path tracked by git: {rel}")
        resolved = (ROOT / rel).resolve()
        if not resolved.is_relative_to(ROOT) or not resolved.is_file():
            raise RuntimeError(f"invalid tracked path: {rel}")
    return paths


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--no-zip", action="store_true")
    args = parser.parse_args()
    out = args.output.resolve()
    zip_path = out.with_suffix(".zip")
    if out.is_relative_to(ROOT):
        raise SystemExit("output directory must be outside the repository working tree")
    if out.exists():
        raise SystemExit(f"output directory already exists; refusing to overwrite: {out}")
    if not args.no_zip and zip_path.exists():
        raise SystemExit(f"zip already exists; refusing to overwrite: {zip_path}")

    paths = tracked_files()
    out.mkdir(parents=True)
    # 1. Curated complete tracked project snapshot (relative links stay valid).
    for rel in paths:
        copy_file(ROOT / rel, out / rel)

    # 2. Course-named code aliases plus explicit stage-4 copies.
    code = out / "code"
    merge(code / "procedure.sql", [STAGE3_SQL / "21a_master_programmability.sql", STAGE3_SQL / "21b_order_programmability.sql", STAGE3_SQL / "21c_inventory_programmability.sql"], "Third-stage procedures; run order is documented as 21b -> 21a -> 21c.")
    extract_functions(code / "function.sql", [STAGE3_SQL / "21a_master_programmability.sql", STAGE3_SQL / "21c_inventory_programmability.sql"])
    merge(code / "trigger.sql", [STAGE3_SQL / "22b_order_triggers.sql", STAGE3_SQL / "22c_inventory_triggers.sql"], "Third-stage order and inventory triggers.")
    merge(code / "window_query.sql", [STAGE3_SQL / "23a_window_queries.sql", STAGE3_SQL / "23b_window_queries.sql"], "Third-stage window queries.")
    copy_file(STAGE3_SQL / "24b_recursive_query.sql", code / "recursive_query.sql")
    copy_file(STAGE3_SQL / "25b_tx_order_completion.sql", code / "order_transaction.sql")
    copy_file(STAGE3_SQL / "25c_tx_replenishment_receipt.sql", code / "restock_transaction.sql")
    copy_file(STAGE4_SQL / "33_restock_transaction.sql", code / "prediction_restock_transaction.sql")
    for name in ("26a_isolation_experiment.sql", "26b_order_concurrency.sql", "26c_lock_deadlock_experiment.sql"):
        copy_file(STAGE3_SQL / name, code / name)
    for src in sorted(STAGE4_SQL.glob("*.sql")):
        copy_file(src, code / "stage4" / src.name)
    for src in sorted((ROOT / "tools").glob("*.py")):
        copy_file(src, code / "tools" / src.name)
    for src in sorted((ROOT / "tests" / "stage4").glob("*")):
        if src.is_file() and src.suffix in {".py", ".sql", ".md", ".txt"}:
            copy_file(src, code / "tests" / "stage4" / src.name)
    for src in sorted((ROOT / "app").rglob("*")):
        if src.is_file() and src.suffix in {".py", ".html", ".css", ".js", ".svg", ".png"} and "__pycache__" not in src.parts:
            rel = src.relative_to(ROOT / "app")
            copy_file(src, code / "app" / rel)

    # 3. Flat report bundle for readers who only open report/.
    report = out / "report"
    report.mkdir(parents=True, exist_ok=True)
    report_sources = [
        ("阶段报告.md", DOCS / "reports" / "阶段报告.md"),
        ("team-division.md", DOCS / "team-division.md"),
        ("submission-manifest.md", DOCS / "submission-manifest.md"),
        ("presentation.md", DOCS / "presentation.md"),
        ("a-course-summary.md", DOCS / "a-course-summary.md"),
        ("b-validation.md", DOCS / "b-validation.md"),
        ("b-course-summary.md", DOCS / "b-course-summary.md"),
        ("c-course-summary.md", DOCS / "c-course-summary.md"),
        ("dataset-notes.md", DOCS / "dataset-notes.md"),
        ("c-prediction-writeback.md", DOCS / "c-prediction-writeback.md"),
        ("c-week17-handoff.md", DOCS / "c-week17-handoff.md"),
        ("AI使用记录.md", ROOT / "docs" / "AI使用记录.md"),
    ]
    for name, src in report_sources:
        if not src.is_file():
            raise FileNotFoundError(src)
        # Flat report copies keep working relative links by resolving each
        # original target against its repository location, then prefixing the
        # snapshot path (../docs/..., ../result/..., ../tools/...).
        def rewrite(match: re.Match) -> str:
            target = match.group(1)
            if "://" in target or target.startswith(("#", "/")):
                return match.group(0)
            path, marker, fragment = target.partition("#")
            if not path:
                return match.group(0)
            resolved = (src.parent / path).resolve()
            if not resolved.is_relative_to(ROOT):
                return match.group(0)
            rel = resolved.relative_to(ROOT).as_posix()
            new_target = posixpath.relpath(rel, "report") + marker + fragment
            return f"]({new_target})"
        text = re.sub(r"\]\(([^)]+)\)", rewrite, src.read_text(encoding="utf-8"))
        (report / name).write_text(text, encoding="utf-8", newline="\n")

    readme = (
        "# KFC-DB 第四阶段与全学期提交包（教学 v3.0）\n\n"
        "本目录由 `tools/build_stage4_submission.py` 从 Git 已跟踪文件生成，是完整仓库快照加课程命名别名。\n\n"
        "- `README.md`：环境、依赖、目录、脚本顺序及 NL2SQL/预测补货复现。\n"
        "- `code/`：第三阶段教学命名汇总文件；`code/stage4/` 为本阶段全部 SQL；`code/tools/`、`code/tests/stage4/`、`code/app/` 为源码副本，完整路径仍在 `sql/`、`tools/`、`tests/`、`app/`。\n"
        "- `result/stage4/`：两轮 NL2SQL、两套销量数据、模型归档、A 复核、C 写回/回补证据；`result/stage1—3/` 保留历史基线。\n"
        "- `report/`：组级阶段报告、分工、提交清单、A/B/C 课程总结、数据/接口/交接说明与 AI 记录；`docs/`、`AI使用记录.md` 保留原路径。\n\n"
        "数据库增量 v1.2/v1.3；本机展示主库为 v1.1。模拟历史是合成教学数据，已有订单导出只是零基线，不是真实经营预测成绩。\n"
        "本包从 `git ls-files` 生成，不含 `.git/`、`.venv/`、`.env*`、`.demo/`、任务清单、桌面讲解、备份或密钥；未读取任何 API key。\n"
        "先在实验库复跑，不要对主库执行收货测试。\n"
    )
    (out / "SUBMISSION-README.md").write_text(readme, encoding="utf-8")
    (out / "AI使用记录.md").write_text((ROOT / "docs" / "AI使用记录.md").read_text(encoding="utf-8"), encoding="utf-8")

    if not args.no_zip:
        with zipfile.ZipFile(zip_path, "x", zipfile.ZIP_DEFLATED) as zf:
            for path in sorted(out.rglob("*")):
                if path.is_file():
                    zf.write(path, (Path(out.name) / path.relative_to(out)).as_posix())
        print(zip_path)
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
