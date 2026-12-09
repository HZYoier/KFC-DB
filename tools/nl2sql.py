"""Generate SQL for the stage-4 question list.

The script is intentionally small and stdlib-only. It reads the schema context
and prompt template, sends each question to an Anthropic-compatible Messages
API, and saves the raw answer plus metadata. No key is written to disk.

Usage (from the repository root):

    # dry run: only write the exact prompts, no network call
    python tools/nl2sql.py --dry-run

    # real round 1, after ANTHROPIC_API_KEY is set in the environment
    python tools/nl2sql.py --round 1

Environment:
    ANTHROPIC_API_KEY   required for a real call
    NL2SQL_MODEL        optional, default claude-sonnet-5-5
    NL2SQL_ENDPOINT     optional, default https://api.anthropic.com/v1/messages
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MODEL = "claude-sonnet-5-5"
DEFAULT_ENDPOINT = "https://api.anthropic.com/v1/messages"


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def load_questions(path: Path) -> list[tuple[str, str]]:
    text = read(path)
    pattern = re.compile(r"(?ms)^###\s+(Q\d+)\s+([^\n]+)\n(.*?)(?=^###\s+Q\d+\s+|\Z)")
    questions = []
    for match in pattern.finditer(text):
        label, title, body = match.group(1), match.group(2).strip(), match.group(3).strip()
        questions.append((label, f"{title}\n\n{body}"))
    if not questions:
        raise SystemExit(f"no questions found in {path}")
    return questions


def build_prompt(template: str, schema: str, question: str) -> str:
    return template.replace("{{SCHEMA_CONTEXT}}", schema).replace("{{QUESTION}}", question)


def call_api(prompt: str, model: str, endpoint: str, api_key: str) -> str:
    body = {
        "model": model,
        "max_tokens": 1600,
        "temperature": 0,
        "messages": [{"role": "user", "content": prompt}],
    }
    request = urllib.request.Request(
        endpoint,
        data=json.dumps(body).encode("utf-8"),
        headers={
            "content-type": "application/json",
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=90) as response:
        payload = json.loads(response.read().decode("utf-8"))
    parts = [item.get("text", "") for item in payload.get("content", []) if item.get("type") == "text"]
    return "\n".join(parts).strip()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--schema", type=Path, default=ROOT / "docs" / "stage4" / "schema-context.md")
    parser.add_argument("--questions", type=Path, default=ROOT / "docs" / "stage4" / "questions.md")
    parser.add_argument("--prompt", type=Path, default=ROOT / "docs" / "stage4" / "prompt-v1.md")
    parser.add_argument("--round", type=int, choices=(1, 2), default=1)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--model", default=os.environ.get("NL2SQL_MODEL", DEFAULT_MODEL))
    parser.add_argument("--endpoint", default=os.environ.get("NL2SQL_ENDPOINT", DEFAULT_ENDPOINT))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    out = args.out or ROOT / "result" / "stage4" / f"nl2sql-round{args.round}"
    out.mkdir(parents=True, exist_ok=True)
    schema = read(args.schema)
    template = read(args.prompt)
    questions = load_questions(args.questions)
    api_key = (os.environ.get("ANTHROPIC_API_KEY") or "").strip()

    if not args.dry_run and not api_key:
        print("ANTHROPIC_API_KEY is not set; use --dry-run or export the key first.", file=sys.stderr)
        return 2

    failed = 0
    for label, question in questions:
        prompt = build_prompt(template, schema, question)
        prompt_path = out / f"{label}.prompt.txt"
        prompt_path.write_text(prompt, encoding="utf-8")
        if args.dry_run:
            print(f"{label}: prompt written to {prompt_path}")
            continue
        started = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        try:
            answer = call_api(prompt, args.model, args.endpoint, api_key)
        except (urllib.error.URLError, TimeoutError, ValueError) as exc:
            failed += 1
            (out / f"{label}.error.txt").write_text(f"{type(exc).__name__}: {exc}\n", encoding="utf-8")
            print(f"{label}: ERROR {type(exc).__name__}", file=sys.stderr)
            continue
        (out / f"{label}.txt").write_text(answer + "\n", encoding="utf-8")
        (out / f"{label}.meta.json").write_text(
            json.dumps({"question": label, "model": args.model, "started_at": started,
                        "prompt": str(prompt_path.relative_to(ROOT))},
                       ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print(f"{label}: ok")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
