#!/usr/bin/env python3
"""Lightweight workspace discovery (JSON). Optionally shells to upstream scanner if present."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from _bootstrap import ensure_package


def main() -> int:
    parser = argparse.ArgumentParser(description="Discover ContextGuard-relevant workspace files")
    parser.add_argument("--path", default=".")
    args = parser.parse_args()
    root = Path(args.path).resolve()
    ensure_package()

    out = {
        "root": str(root),
        "contracts_dirs": [],
        "env_example": None,
        "sql_files": [],
        "skill_dirs": [],
        "upstream_scanner": None,
    }
    for p in root.rglob("contracts"):
        if p.is_dir() and any(p.glob("**/*.yaml")):
            out["contracts_dirs"].append(str(p))
    env_ex = root / ".env.example"
    if env_ex.is_file():
        out["env_example"] = str(env_ex)
    out["sql_files"] = [str(p) for p in list(root.rglob("*.sql"))[:50]]
    for skill in (root / "skills" / "contextguard", root / ".agents" / "skills" / "contextguard"):
        if (skill / "SKILL.md").is_file():
            out["skill_dirs"].append(str(skill))
    upstream = (
        root
        / ".agents"
        / "skills"
        / "gcp-knowledge-grounding"
        / "scripts"
        / "scan_ungrounded_sql.py"
    )
    if upstream.is_file():
        out["upstream_scanner"] = str(upstream)
        try:
            proc = subprocess.run(
                [sys.executable, str(upstream), "--path", str(root), "--json"],
                capture_output=True,
                text=True,
                check=False,
                timeout=60,
            )
            out["upstream_scan_exit"] = proc.returncode
            if proc.stdout.strip():
                out["upstream_scan_preview"] = proc.stdout.strip()[:2000]
        except Exception as exc:  # noqa: BLE001
            out["upstream_scan_error"] = str(exc)
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
