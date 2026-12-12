#!/usr/bin/env python3
"""Freeze digests for the primary comparative benchmark."""

from __future__ import annotations

import hashlib
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "artifacts" / "evaluation"
OUT.mkdir(parents=True, exist_ok=True)


def digest_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def digest_tree(path: Path, pattern: str = "**/*") -> str:
    h = hashlib.sha256()
    for p in sorted(path.glob(pattern)):
        if p.is_file():
            h.update(p.relative_to(ROOT).as_posix().encode())
            h.update(p.read_bytes())
    return h.hexdigest()


def main() -> None:
    commit = subprocess.check_output(
        ["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True
    ).strip()
    manifest = {
        "frozen_at": datetime.now(UTC).isoformat(),
        "git_commit": commit,
        "label": "development_regression_benchmark",
        "note": (
            "The 22 golden cases were used during engine development. "
            "Treat measured results as regression evaluation, not unseen generalization."
        ),
        "digests": {
            "golden_cases": digest_file(ROOT / "eval" / "golden_cases.jsonl"),
            "adversarial_cases": digest_file(ROOT / "eval" / "adversarial_cases.jsonl"),
            "benchmark_configs": digest_file(ROOT / "eval" / "benchmark_configs.json"),
            "contracts": digest_tree(ROOT / "contracts", "**/*.yaml"),
            "reference_calculator": digest_file(ROOT / "eval" / "reference_calculator.py"),
            "canonical_sql": digest_tree(ROOT / "sql" / "canonical", "**/*.sql"),
            "generated_data_meta": digest_file(
                ROOT / "data" / "generated" / "generation_meta.json"
            ),
        },
        "dataset": "fitops_secure",
        "raw_dataset": "fitops",
        "model": "gemini-3-flash-preview",
        "location": "global",
        "budgets": {"max_gemini": 110, "max_bq_jobs": 200, "max_bytes_billed": 100_000_000},
    }
    path = OUT / "run-manifest.json"
    path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
