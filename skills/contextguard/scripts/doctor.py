#!/usr/bin/env python3
"""Environment diagnostics — delegates to contextguard.cli doctor."""

from __future__ import annotations

import argparse

from _bootstrap import ensure_package


def main() -> int:
    parser = argparse.ArgumentParser(description="ContextGuard doctor")
    parser.parse_args()
    ensure_package()
    from contextguard.cli import main as cli_main

    return cli_main(["doctor"])


if __name__ == "__main__":
    raise SystemExit(main())
