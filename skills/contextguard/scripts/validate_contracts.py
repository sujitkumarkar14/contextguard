#!/usr/bin/env python3
"""Validate YAML contracts — delegates to contextguard.cli."""

from __future__ import annotations

import argparse

from _bootstrap import ensure_package


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate ContextGuard contracts")
    parser.add_argument("--contracts", default=None)
    args = parser.parse_args()
    ensure_package()
    from contextguard.cli import main as cli_main

    argv = ["validate-contracts"]
    if args.contracts:
        argv.extend(["--contracts", args.contracts])
    return cli_main(argv)


if __name__ == "__main__":
    raise SystemExit(main())
