"""Generate SQL for the stage-4 question list.

The script is intentionally small and stdlib-only. It reads the schema context
and prompt template, sends each question to an Anthropic- or OpenAI-compatible
chat API, and saves the raw answer plus metadata. No key is written to disk.

Usage (from the repository root):

    # dry run: only write the exact prompts, no network call
    python tools/nl2sql.py --dry-run

    # real round 1 / round 2; round N reads docs/stage4/prompt-vN.md by default
    python tools/nl2sql.py --round 1
    python tools/nl2sql.py --round 2

Environment / local `.env.stage4`:
    NL2SQL_PROVIDER     anthropic | deepseek | openai (default anthropic)
    ANTHROPIC_API_KEY   required for anthropic
    DEEPSEEK_API_KEY    required for deepseek
    OPENAI_API_KEY      required for openai
    NL2SQL_MODEL        optional provider default
    NL2SQL_ENDPOINT     optional provider default

The key is read from the process environment or the git-ignored `.env.stage4`;
it is sent only in the provider's authorization header and is never written to
the prompt, answer, metadata, or console output.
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
PROVIDER_DEFAULTS = {
    "anthropic": ("claude-sonnet-5-5", "https://api.anthropic.com/v1/messages", "ANTHROPIC_API_KEY"),
    "deepseek": ("deepseek-chat", "https://api.deepseek.com/chat/completions", "DEEPSEEK_API_KEY"),
    "openai": ("gpt-4o-mini", "https://api.openai.com/v1/chat/completions", "OPENAI_API_KEY"),
}


def load_local_env() -> None:
    """Load ignored .env.stage4 without overriding explicit environment values."""
    path = ROOT / ".env.stage4"
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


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


def call_api(prompt: str, provider: str, model: str, endpoint: str, api_key: str) -> tuple[str, dict]:
    body = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
    }
    if provider == "anthropic":
        body.update({"max_tokens": 1600, "temperature": 0})
        headers = {
            "content-type": "application/json",
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
        }
    else:
        # DeepSeek and OpenAI-compatible Chat Completions.
        body.update({"max_tokens": 1600, "temperature": 0})
        headers = {
            "content-type": "application/json",
            "Authorization": "Bearer " + api_key,
        }
    request = urllib.request.Request(
        endpoint,
        data=json.dumps(body).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=90) as response:
        payload = json.loads(response.read().decode("utf-8"))
    usage = payload.get("usage") or {}
    if provider == "anthropic":
        parts = [item.get("text", "") for item in payload.get("content", []) if item.get("type") == "text"]
        return "\n".join(parts).strip(), usage
    choices = payload.get("choices") or []
    if not choices:
        raise ValueError("provider response has no choices")
    return (choices[0].get("message", {}).get("content") or "").strip(), usage


def main() -> int:
    load_local_env()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--schema", type=Path, default=ROOT / "docs" / "stage4" / "schema-context.md")
    parser.add_argument("--questions", type=Path, default=ROOT / "docs" / "stage4" / "questions.md")
    parser.add_argument("--prompt", type=Path, default=None,
                        help="prompt template; defaults to docs/stage4/prompt-v<round>.md")
    parser.add_argument("--round", type=int, choices=(1, 2), default=1)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--provider", choices=("anthropic", "deepseek", "openai"),
                        default=os.environ.get("NL2SQL_PROVIDER", "anthropic"))
    parser.add_argument("--model", default=None)
    parser.add_argument("--endpoint", default=None)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    default_model, default_endpoint, key_name = PROVIDER_DEFAULTS[args.provider]
    args.model = args.model or os.environ.get("NL2SQL_MODEL") or default_model
    args.endpoint = args.endpoint or os.environ.get("NL2SQL_ENDPOINT") or default_endpoint

    if args.prompt is None:
        args.prompt = ROOT / "docs" / "stage4" / f"prompt-v{args.round}.md"
    if not args.prompt.is_file():
        print(f"prompt template not found: {args.prompt}", file=sys.stderr)
        return 2
    out = args.out or ROOT / "result" / "stage4" / f"nl2sql-round{args.round}"
    out.mkdir(parents=True, exist_ok=True)
    schema = read(args.schema)
    template = read(args.prompt)
    questions = load_questions(args.questions)
    api_key = (os.environ.get(key_name) or "").strip()

    if not args.dry_run and not api_key:
        print(f"{key_name} is not set; use --dry-run or put it in local .env.stage4.", file=sys.stderr)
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
        t0 = time.perf_counter()
        try:
            answer, usage = call_api(prompt, args.provider, args.model, args.endpoint, api_key)
        except (urllib.error.URLError, TimeoutError, ValueError) as exc:
            failed += 1
            (out / f"{label}.error.txt").write_text(f"{type(exc).__name__}: {exc}\n", encoding="utf-8")
            print(f"{label}: ERROR {type(exc).__name__}", file=sys.stderr)
            continue
        (out / f"{label}.txt").write_text(answer + "\n", encoding="utf-8")
        (out / f"{label}.meta.json").write_text(
            json.dumps({"question": label, "provider": args.provider, "model": args.model,
                        "started_at": started,
                        "finished_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                        "duration_ms": round((time.perf_counter() - t0) * 1000),
                        "usage": usage,
                        "prompt_template": str(args.prompt.relative_to(ROOT)) if args.prompt.is_relative_to(ROOT) else str(args.prompt),
                        "prompt": str(prompt_path.relative_to(ROOT))},
                       ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print(f"{label}: ok")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
