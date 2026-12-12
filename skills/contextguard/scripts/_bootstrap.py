"""Ensure the ContextGuard package is importable when scripts run from the skill tree."""

from __future__ import annotations

import sys
from pathlib import Path


def ensure_package() -> Path | None:
    here = Path(__file__).resolve()
    repo_root: Path | None = None
    for parent in here.parents:
        candidate = parent / "pyproject.toml"
        src = parent / "src"
        if candidate.is_file() and src.is_dir():
            text = candidate.read_text(encoding="utf-8", errors="ignore")
            if "contextguard" in text:
                repo_root = parent
                if str(src) not in sys.path:
                    sys.path.insert(0, str(src))
                break
    try:
        import contextguard  # noqa: F401
    except ImportError as exc:  # pragma: no cover
        raise SystemExit(
            "contextguard package not importable. Install from the package root: "
            "pip install -e '.[dev]'  (skill scripts delegate to the package; "
            "an adjacent checkout is optional once the package is installed)"
        ) from exc
    return repo_root
