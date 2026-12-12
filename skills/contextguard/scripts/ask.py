#!/usr/bin/env python3
"""Guarded NL ask — delegates to contextguard.cli ask (FitOps-oriented engine)."""

from __future__ import annotations

import argparse

from _bootstrap import ensure_package


def main() -> int:
    parser = argparse.ArgumentParser(description="Guarded analytics question")
    parser.add_argument("question")
    args = parser.parse_args()
    ensure_package()
    from contextguard.cli import main as cli_main

    return cli_main(["ask", args.question])


if __name__ == "__main__":
    raise SystemExit(main())
