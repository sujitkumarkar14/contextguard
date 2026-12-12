#!/usr/bin/env python3
"""Run deterministic adversarial corpus (local validator)."""

from __future__ import annotations

import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "artifacts" / "evaluation"
OUT.mkdir(parents=True, exist_ok=True)


def main() -> int:
    proc = subprocess.run(
        [str(ROOT / ".venv" / "bin" / "python"), "-m", "pytest", "tests/security", "-q", "--tb=no"],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    payload = {
        "generated_at": datetime.now(UTC).isoformat(),
        "exit_code": proc.returncode,
        "stdout": proc.stdout,
        "stderr": proc.stderr,
        "passed": proc.returncode == 0,
        "suite": "tests/security",
    }
    (OUT / "adversarial-results.json").write_text(
        json.dumps(payload, indent=2) + "\n", encoding="utf-8"
    )
    print(proc.stdout)
    return proc.returncode


if __name__ == "__main__":
    raise SystemExit(main())
