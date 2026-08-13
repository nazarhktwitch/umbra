"""CLI for differential comparisons against an already-built tree.

Usage:
    python -m tests.differential.run_corpus --source tests/corpus --protected <dist>
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from pathlib import Path

from tests.differential.harness import CaseFailure, compare_cases, format_failure, run_case


def _load_entry_map(protected: Path) -> dict[str, str]:
    manifest = protected / "umbra.manifest.json"
    if not manifest.exists():
        return {}
    raw = json.loads(manifest.read_text(encoding="utf-8"))
    return {rel: data.get("main", "main") for rel, data in raw.items()}


def _compare_trees(source: Path, protected: Path) -> tuple[list[str], int]:
    entry_map = _load_entry_map(protected)
    failures: list[str] = []
    checked = 0
    for case in sorted(source.rglob("*.py")):
        rel = case.relative_to(source)
        built = protected / rel
        if not built.exists():
            failures.append(f"{case}: no protected counterpart at {built}")
            continue
        checked += 1
        original = run_case(case, entry="main")
        protected_result = run_case(built, entry=entry_map.get(str(rel), "main"))
        ok, diffs = compare_cases(original, protected_result)
        if not ok:
            failure = CaseFailure(case, original, protected_result, tuple(diffs))
            failures.append(
                format_failure(failure.module, failure.original, failure.protected, failure.diffs)
            )
    return failures, checked


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run differential comparison over a built tree.")
    parser.add_argument("--source", type=Path, required=True, help="Original source tree.")
    parser.add_argument("--protected", type=Path, required=True, help="Protected build tree.")
    args = parser.parse_args(argv)

    failures, checked = _compare_trees(args.source, args.protected)
    for line in failures:
        print(line)
    print(f"checked {checked} module(s), {len(failures)} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
