"""ContextGuard CLI."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from contextguard.config import Settings
from contextguard.contract_loader import get_contract, load_contracts
from contextguard.reporting import answer_to_json
from contextguard.sql_validator import validate_sql


def cmd_doctor(_: argparse.Namespace) -> int:
    settings = Settings.from_env()
    print("ContextGuard doctor")
    print(f"  project={settings.project_id}")
    print(f"  runtime_sa={settings.runtime_sa}")
    print(f"  context_mode={settings.context_mode}")
    print(f"  gemini_model={settings.gemini_model} @ {settings.gemini_location}")
    print(f"  fitops_dataset={settings.fitops_dataset}")
    print(f"  fitops_raw_dataset={settings.fitops_raw_dataset}")
    print(f"  max_bytes_billed={settings.maximum_bytes_billed}")
    print(f"  query_result_timeout_s={settings.query_timeout_seconds}")
    print(f"  gemini_http_timeout_s={settings.gemini_timeout_seconds}")
    try:
        bundle = load_contracts(settings.contracts_dir)
        print(f"  contracts_loaded={len(bundle.contracts)}")
    except Exception as exc:  # noqa: BLE001
        print(f"  contracts_error={exc}")
        return 1
    if settings.context_mode == "fixture":
        print(
            "  NOTE: fixture mode grounds ask() from local markdown only; "
            "metric ask still calls Gemini and BigQuery. Use audit-sql for offline validation."
        )
    if settings.context_mode == "live" and not settings.project_id:
        print("  FAIL: PROJECT_ID required for live mode")
        return 1
    if settings.context_mode == "live" and not settings.runtime_sa:
        print("  FAIL: CONTEXTGUARD_RUNTIME_SA required (no admin ADC runtime fallback)")
        return 1
    print("  ok")
    return 0


def cmd_ask(args: argparse.Namespace) -> int:
    from contextguard.pipeline import ContextGuardPipeline

    pipe = ContextGuardPipeline()
    result = pipe.ask(args.question)
    print(answer_to_json(result))
    if result.execution_status == "ok":
        return 0
    if result.abstained:
        return 2
    return 1


def cmd_audit_sql(args: argparse.Namespace) -> int:
    """Offline-capable SQL audit against local contracts (no cloud required)."""
    from contextguard.models import ExecutionRoute, GuardedAnswer, ValidationCheck

    settings = Settings.from_env()
    contracts_dir = Path(args.contracts) if args.contracts else settings.contracts_dir
    dataset = args.dataset or settings.fitops_dataset
    sql = Path(args.file).read_text(encoding="utf-8")
    bundle = load_contracts(contracts_dir)
    contract = get_contract(bundle, args.metric, policy_version=args.policy_version)
    result = validate_sql(
        sql,
        contract,
        allowed_datasets={dataset},
        allowed_project=settings.project_id,
    )
    answer = GuardedAnswer(
        metric_id=args.metric,
        policy_version=contract.policy_version,
        original_sql_proposal=sql,
        validation_checks=[
            ValidationCheck(
                name="sql_ast_validation",
                passed=result.ok,
                detail="; ".join(result.reasons) if result.reasons else "ok",
            )
        ],
        execution_status="audit_only",
        route=ExecutionRoute.REJECTED if not result.ok else ExecutionRoute.INITIAL,
        failure_reasons=result.reasons,
    )
    print(answer_to_json(answer))
    return 0 if result.ok else 1


def cmd_validate_contracts(args: argparse.Namespace) -> int:
    settings = Settings.from_env()
    contracts_dir = Path(args.contracts) if args.contracts else settings.contracts_dir
    bundle = load_contracts(contracts_dir)
    print(
        json.dumps(
            {
                "contracts": len(bundle.contracts),
                "status": "ok",
                "contracts_dir": str(contracts_dir),
                "metric_ids": sorted({c.metric_id for c in bundle.contracts}),
            },
            indent=2,
        )
    )
    return 0


def cmd_benchmark(_: argparse.Namespace) -> int:
    print(
        json.dumps(
            {
                "status": "not_run",
                "message": (
                    "Use eval/benchmark_runner.py --execute --approve-token "
                    "<BUDGET_APPROVED_TOKEN> only after explicit budget approval. "
                    "CLI stub does not run cloud eval."
                ),
            },
            indent=2,
        )
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="contextguard", description="ContextGuard CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_doc = sub.add_parser("doctor", help="Readiness checks")
    p_doc.set_defaults(func=cmd_doctor)

    p_ask = sub.add_parser("ask", help="Ask a guarded analytics question (FitOps engine)")
    p_ask.add_argument("question")
    p_ask.set_defaults(func=cmd_ask)

    p_audit = sub.add_parser(
        "audit-sql", help="Validate SQL against a metric contract (offline OK)"
    )
    p_audit.add_argument("--file", required=True)
    p_audit.add_argument("--metric", required=True)
    p_audit.add_argument("--policy-version", default=None)
    p_audit.add_argument(
        "--contracts", default=None, help="Contracts directory (default: ./contracts)"
    )
    p_audit.add_argument("--dataset", default=None, help="Allowed dataset name for source checks")
    p_audit.set_defaults(func=cmd_audit_sql)

    p_val = sub.add_parser("validate-contracts", help="Load and validate YAML contracts")
    p_val.add_argument("--contracts", default=None, help="Contracts directory")
    p_val.set_defaults(func=cmd_validate_contracts)

    p_bench = sub.add_parser("benchmark", help="Comparative benchmark stub (requires approval)")
    p_bench.set_defaults(func=cmd_benchmark)

    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
