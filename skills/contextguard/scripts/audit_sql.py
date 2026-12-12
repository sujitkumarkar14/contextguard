#!/usr/bin/env python3
"""Offline SQL audit — delegates to contextguard.cli audit-sql."""

from __future__ import annotations

import argparse

from _bootstrap import ensure_package


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit SQL against a business contract")
    parser.add_argument("--file", required=True)
    parser.add_argument("--metric", required=True)
    parser.add_argument("--policy-version", default=None)
    parser.add_argument("--contracts", default=None)
    parser.add_argument("--dataset", default=None)
    args = parser.parse_args()
    ensure_package()
    from contextguard.cli import main as cli_main

    argv = ["audit-sql", "--file", args.file, "--metric", args.metric]
    if args.policy_version:
        argv.extend(["--policy-version", args.policy_version])
    if args.contracts:
        argv.extend(["--contracts", args.contracts])
    if args.dataset:
        argv.extend(["--dataset", args.dataset])
    return cli_main(argv)


if __name__ == "__main__":
    raise SystemExit(main())
