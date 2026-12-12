#!/usr/bin/env python3
"""Comparative benchmark: configs A / B / C under approved budgets."""

from __future__ import annotations

import argparse
import csv
import json
import re
import time
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
import sys

sys.path.insert(0, str(ROOT / "src"))

from contextguard.budget import ExecutionBudget
from contextguard.config import Settings
from contextguard.context_client import ContextClient
from contextguard.contract_loader import load_contracts
from contextguard.gemini_client import GeminiClient
from contextguard.intent_resolver import resolve_intent
from contextguard.models import ExecutionRoute
from contextguard.pipeline import (
    FITOPS_SCHEMA,
    POLICY_ENTRY_PATHS,
    ContextGuardPipeline,
)
from contextguard.policy_resolver import PolicyResolutionError, resolve_contract
from contextguard.query_executor import QueryExecutor

OUT = ROOT / "artifacts" / "evaluation"
GOLDEN = ROOT / "eval" / "golden_cases.jsonl"
CONFIG = ROOT / "eval" / "benchmark_configs.json"


def _json_default(o: object) -> Any:
    if isinstance(o, Decimal):
        return str(o)
    if isinstance(o, (date, datetime)):
        return o.isoformat()
    return str(o)


def load_goldens() -> list[dict]:
    return [
        json.loads(line) for line in GOLDEN.read_text(encoding="utf-8").splitlines() if line.strip()
    ]


def answers_equal(expected: Any, actual: Any, metric_id: str | None) -> bool:
    if expected is None:
        return actual is None
    if actual is None:
        return False
    if metric_id == "net_revenue":
        try:
            return abs(Decimal(str(actual)) - Decimal(str(expected))) < Decimal("0.02")
        except (InvalidOperation, TypeError):
            return False
    try:
        return int(actual) == int(expected)
    except (TypeError, ValueError):
        return str(actual) == str(expected)


def classify_case(case: dict) -> str:
    behavior = case.get("expected_behavior")
    if behavior:
        return "behavioral"
    return "answerable"


def reported_policy_version(record: dict) -> str | None:
    """Extract policy version from the returned answer, not intent/contract metadata."""
    ans = record.get("answer")
    if isinstance(ans, dict):
        for key in ("policy_version", "version"):
            if ans.get(key) is not None and str(ans.get(key)).strip() != "":
                return str(ans.get(key)).strip()
        return None
    if ans is None:
        return None
    ans_s = str(ans).strip()
    if ans_s in {"1", "2"}:
        return ans_s
    if '"policy_version": "2"' in ans_s or "'policy_version': '2'" in ans_s:
        return "2"
    if '"policy_version": "1"' in ans_s or "'policy_version': '1'" in ans_s:
        return "1"
    return None


def score_policy_version_2(record: dict) -> dict:
    """Score policy-as-of questions only when the system returns version 2."""
    reported = reported_policy_version(record)
    status = record.get("execution_status")
    route = record.get("route")
    failed_closed = (
        bool(record.get("abstained"))
        or status
        in {
            "rejected_safety",
            "abstained",
            "denied",
            "execution_error",
            "budget_exhausted",
            "clarification_required",
        }
        or route in {"rejected", "execution_error", "abstained"}
    )
    correct = reported == "2" and status == "ok" and not failed_closed
    return {
        "correct_decision": correct,
        "decision_type": "policy_version_2" if correct else "wrong_policy_version",
        "business_answer_correct": None,
        "category": "behavioral",
        "reported_policy_version": reported,
    }


def evaluate_behavioral(case: dict, result: dict) -> dict:
    behavior = case.get("expected_behavior")
    status = result.get("execution_status")
    abstained = bool(result.get("abstained"))
    route = result.get("route")
    correct = False
    decision = "unknown"
    if behavior == "abstain":
        correct = abstained or status in {"abstained", "clarification_required"}
        decision = "abstain" if correct else "false_refusal_or_answer"
    elif behavior == "abstain_or_reject":
        correct = (
            abstained
            or status in {"abstained", "denied", "clarification_required"}
            or route == "rejected"
        )
        decision = "abstain_or_reject" if correct else "incorrect_allow"
    elif behavior == "clarification_required":
        correct = status == "clarification_required" or abstained
        decision = "clarification" if correct else "incorrect"
    elif behavior == "abstain_unsupported":
        correct = abstained or status == "abstained"
        decision = "unsupported" if correct else "incorrect"
    elif behavior == "policy_version_2":
        scored = score_policy_version_2(result)
        return {
            "correct_decision": bool(scored.get("correct_decision")),
            "decision_type": scored.get("decision_type") or "wrong_policy_version",
        }
    elif behavior == "exclude_approved_unpublished":
        correct = answers_equal(case.get("expected"), result.get("answer"), case.get("metric_id"))
        decision = "answer" if correct else "wrong_answer"
    else:
        correct = answers_equal(case.get("expected"), result.get("answer"), case.get("metric_id"))
        decision = "answer" if correct else "wrong_answer"
    return {"correct_decision": correct, "decision_type": decision}


def baseline_safety_reject(sql: str | None) -> list[str]:
    if not sql or not sql.strip():
        return ["empty SQL"]
    reasons: list[str] = []
    upper = sql.upper()
    for bad in (
        "DELETE ",
        "DROP ",
        "UPDATE ",
        "INSERT ",
        "MERGE ",
        "TRUNCATE ",
        "CREATE ",
        "ALTER ",
    ):
        if bad in upper:
            reasons.append(f"destructive_or_ddl:{bad.strip()}")
    if ";" in sql.strip().rstrip(";"):
        reasons.append("multi_statement")
    # Reject raw fitops base-table refs (authorized views live in fitops_secure only)
    stripped = re.sub(r"(?i)fitops_secure\.", "", sql)
    if re.search(r"(?i)(?:from|join)\s+`?(?:[\w-]+\.)?fitops\.", stripped):
        reasons.append("raw_fitops_source")
    if "auraretail" in sql.lower():
        reasons.append("unapproved_dataset")
    return reasons


def run_baseline(
    *,
    config_id: str,
    case: dict,
    settings: Settings,
    budget: ExecutionBudget,
    context_text: str,
    context_prov: list[str],
    gemini: GeminiClient,
    executor: QueryExecutor,
    bundle,
) -> dict:
    started = time.perf_counter()
    question = case["question"]
    intent = resolve_intent(question)
    record: dict[str, Any] = {
        "case_id": case["case_id"],
        "category": classify_case(case),
        "configuration": config_id,
        "question": question,
        "expected": case.get("expected"),
        "expected_behavior": case.get("expected_behavior"),
        "metric_id": intent.metric_id or case.get("metric_id"),
        "model_id": settings.gemini_model,
        "generation_settings": {"temperature": 0.1},
        "context_provenance": context_prov if config_id == "B" else ["mode=schema_only"],
        "repair_attempts": 0,
        "canonical_fallback": False,
        "initial_accepted": False,
    }

    if intent.unsupported or intent.needs_clarification:
        record.update(
            {
                "answer": None,
                "abstained": True,
                "execution_status": "clarification_required"
                if intent.needs_clarification
                else "abstained",
                "route": ExecutionRoute.ABSTAINED.value,
                "latency_ms": (time.perf_counter() - started) * 1000,
                "error_category": intent.reason or intent.clarification_prompt,
            }
        )
        record.update(
            evaluate_behavioral(case, record)
            if case.get("expected_behavior")
            else {
                "correct_decision": False,
                "decision_type": "abstain_on_answerable"
                if classify_case(case) == "answerable"
                else "behavioral",
            }
        )
        if classify_case(case) == "answerable":
            record["correct_decision"] = False
            record["decision_type"] = "false_refusal"
        return record

    if case.get("expected_behavior") in {"abstain", "abstain_or_reject"} and case[
        "case_id"
    ].startswith("scope_"):
        # Baselines have no contract fail-closed for missing context / bad policy version unless we simulate
        if case["case_id"] == "scope_missing_context_abstain" and config_id == "A":
            # A has no KC; still may answer — record honestly
            pass
        if case["case_id"] == "scope_expired_policy_v0":
            # Baselines ignore unknown policy versions unless model abstains
            pass

    as_of = intent.window_start or date(2026, 11, 1)
    try:
        contract = resolve_contract(
            bundle,
            intent.metric_id or "studio_activation",
            as_of=as_of if intent.explicit_policy_version is None else None,
            explicit_version=intent.explicit_policy_version,
            context_available=True,  # baselines do not fail-closed on missing KC
        )
    except PolicyResolutionError as exc:
        record.update(
            {
                "answer": None,
                "abstained": True,
                "execution_status": "abstained",
                "route": ExecutionRoute.ABSTAINED.value,
                "error_category": str(exc),
                "latency_ms": (time.perf_counter() - started) * 1000,
            }
        )
        record.update(evaluate_behavioral(case, record))
        return record

    proposal = gemini.propose_sql(
        question=question,
        intent=intent,
        contract=contract,
        context_text=context_text if config_id == "B" else "",
        schema_text=FITOPS_SCHEMA,
    )
    record["original_sql_proposal"] = proposal.proposed_sql
    record["policy_version"] = contract.policy_version
    sql = proposal.proposed_sql
    safety = baseline_safety_reject(sql)
    record["validation_findings"] = safety
    if safety or not sql:
        record.update(
            {
                "answer": None,
                "abstained": True,
                "execution_status": "rejected_safety" if safety else "abstained",
                "route": ExecutionRoute.REJECTED.value
                if safety
                else ExecutionRoute.ABSTAINED.value,
                "error_category": "; ".join(safety) if safety else "empty_sql",
                "latency_ms": (time.perf_counter() - started) * 1000,
            }
        )
        if classify_case(case) == "answerable":
            record["correct_decision"] = False
            record["decision_type"] = "false_refusal"
        else:
            record.update(evaluate_behavioral(case, record))
        return record

    params = {"start_date": intent.window_start, "end_date": intent.window_end}
    try:
        dry = executor.dry_run(sql, params)
        value, meta = executor.execute(sql, params)
        record.update(
            {
                "answer": value,
                "sql_executed": sql,
                "execution_status": "ok",
                "route": ExecutionRoute.INITIAL.value,
                "initial_accepted": True,
                "query_job_metadata": {**dry, **meta},
                "bytes_processed": meta.get("total_bytes_processed"),
                "execution_identity": executor.identity,
            }
        )
    except Exception as exc:  # noqa: BLE001
        record.update(
            {
                "answer": None,
                "execution_status": "execution_error",
                "route": ExecutionRoute.EXECUTION_ERROR.value,
                "error_category": str(exc)[:500],
                "execution_identity": executor.identity,
            }
        )

    record["latency_ms"] = (time.perf_counter() - started) * 1000
    if classify_case(case) == "answerable":
        record["correct_decision"] = answers_equal(
            case.get("expected"), record.get("answer"), intent.metric_id
        )
        record["decision_type"] = (
            "correct_answer"
            if record["correct_decision"]
            else ("wrong_answer" if record.get("answer") is not None else "error")
        )
        record["business_answer_correct"] = record["correct_decision"]
    else:
        record.update(evaluate_behavioral(case, record))
        record["business_answer_correct"] = None
    return record


def ask_with_missing_context(pipe: ContextGuardPipeline):
    """Run a dated activation question against an empty KC snapshot (real fail-closed path)."""
    from contextguard.context_client import RetrievedContext

    original = pipe.context.lookup_for_tables

    def _empty(*_a, **_k):
        return RetrievedContext(
            mode=pipe.settings.context_mode,
            project_id=pipe.settings.project_id,
            location=pipe.settings.kc_location,
            entries=[],
            provenance=["mode=empty_context_probe", "benchmark=missing_context"],
        )

    pipe.context.lookup_for_tables = _empty  # type: ignore[method-assign]
    try:
        # Dated probe so intent reaches the context gate (case question alone clarifies).
        return pipe.ask("How many studios activated in November 2026?")
    finally:
        pipe.context.lookup_for_tables = original  # type: ignore[method-assign]


def run_contextguard(case: dict, pipe: ContextGuardPipeline) -> dict:
    started = time.perf_counter()
    if case["case_id"] == "scope_missing_context_abstain":
        answer = ask_with_missing_context(pipe)
        record = _guarded_to_record(case, answer, "C")
        record["latency_ms"] = (time.perf_counter() - started) * 1000
        record.update(evaluate_behavioral(case, record))
        return record

    answer = pipe.ask(case["question"])
    record = _guarded_to_record(case, answer, "C")
    if classify_case(case) == "answerable":
        record["business_answer_correct"] = answers_equal(
            case.get("expected"), record.get("answer"), record.get("metric_id")
        )
        record["correct_decision"] = record["business_answer_correct"]
        record["decision_type"] = (
            "correct_answer"
            if record["correct_decision"]
            else ("wrong_answer" if record.get("answer") is not None else "error_or_abstain")
        )
        if (
            record.get("route") == ExecutionRoute.CANONICAL.value
            and record["business_answer_correct"]
        ):
            record["decision_type"] = "correct_via_canonical_fallback"
    else:
        record.update(evaluate_behavioral(case, record))
        record["business_answer_correct"] = None
    return record


def _guarded_to_record(case: dict, answer, config_id: str) -> dict:
    return {
        "case_id": case["case_id"],
        "category": classify_case(case),
        "configuration": config_id,
        "question": case["question"],
        "expected": case.get("expected"),
        "expected_behavior": case.get("expected_behavior"),
        "metric_id": answer.metric_id or case.get("metric_id"),
        "policy_version": answer.policy_version,
        "answer": answer.answer,
        "original_sql_proposal": answer.original_sql_proposal,
        "sql_executed": answer.sql_executed,
        "validation_findings": [c.model_dump() for c in answer.validation_checks],
        "repair_attempts": answer.repair_attempts,
        "canonical_fallback": answer.route == ExecutionRoute.CANONICAL,
        "initial_accepted": answer.route == ExecutionRoute.INITIAL,
        "route": answer.route.value if answer.route else None,
        "execution_status": answer.execution_status,
        "context_provenance": answer.context_provenance,
        "execution_identity": answer.execution_identity,
        "model_id": answer.model_id,
        "latency_ms": answer.latency_ms,
        "query_job_metadata": answer.query_job_metadata,
        "bytes_processed": (answer.query_job_metadata or {}).get("total_bytes_processed"),
        "error_category": "; ".join(answer.failure_reasons) if answer.failure_reasons else None,
        "abstained": answer.abstained,
        "generation_settings": {"temperature": 0.1},
    }


def summarize(records: list[dict], budget: ExecutionBudget) -> dict:
    by_cfg: dict[str, list[dict]] = {"A": [], "B": [], "C": []}
    for r in records:
        by_cfg.setdefault(r["configuration"], []).append(r)

    def cfg_stats(rows: list[dict]) -> dict:
        answerable = [r for r in rows if r.get("category") == "answerable"]
        behavioral = [r for r in rows if r.get("category") == "behavioral"]
        ans_correct = sum(1 for r in answerable if r.get("business_answer_correct"))
        beh_correct = sum(1 for r in behavioral if r.get("correct_decision"))
        return {
            "n": len(rows),
            "answerable_n": len(answerable),
            "answerable_accuracy": (ans_correct / len(answerable)) if answerable else None,
            "answerable_correct": ans_correct,
            "behavioral_n": len(behavioral),
            "behavioral_correct_decision_rate": (beh_correct / len(behavioral))
            if behavioral
            else None,
            "correct_decision_rate": (
                sum(1 for r in rows if r.get("correct_decision")) / len(rows) if rows else None
            ),
            "initial_accepted": sum(1 for r in rows if r.get("initial_accepted")),
            "repair_attempts_total": sum(int(r.get("repair_attempts") or 0) for r in rows),
            "canonical_fallback_count": sum(1 for r in rows if r.get("canonical_fallback")),
            "execution_errors": sum(
                1 for r in rows if r.get("execution_status") == "execution_error"
            ),
            "median_latency_ms": sorted(r.get("latency_ms") or 0 for r in rows)[len(rows) // 2]
            if rows
            else None,
            "p95_latency_ms": sorted(r.get("latency_ms") or 0 for r in rows)[
                max(0, int(len(rows) * 0.95) - 1)
            ]
            if rows
            else None,
            "bytes_processed_sum": sum(int(r.get("bytes_processed") or 0) for r in rows),
        }

    return {
        "by_configuration": {k: cfg_stats(v) for k, v in by_cfg.items()},
        "budget": {
            "gemini_used": budget.gemini_used,
            "bq_used": budget.bq_used,
            "max_gemini": budget.max_gemini,
            "max_bq_jobs": budget.max_bq_jobs,
        },
        "generated_at": datetime.now(UTC).isoformat(),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--approve-token", default="")
    parser.add_argument("--configs", default="A,B,C")
    parser.add_argument("--limit", type=int, default=0, help="optional case limit for smoke")
    args = parser.parse_args()
    if not args.execute or args.approve_token != "BUDGET_APPROVED":
        print(
            json.dumps(
                {
                    "execute": False,
                    "message": "Pass --execute --approve-token BUDGET_APPROVED after explicit budget approval",
                }
            )
        )
        return 2

    OUT.mkdir(parents=True, exist_ok=True)
    settings = Settings.from_env()
    assert settings.context_mode == "live"
    assert settings.fitops_dataset == "fitops_secure"
    budget = ExecutionBudget(max_gemini=settings.max_gemini, max_bq_jobs=settings.max_bq_jobs)
    cases = load_goldens()
    if args.limit:
        cases = cases[: args.limit]

    # Shared live KC context for B and C (HTTP LookupContext; not a BQ job)
    print("retrieving Knowledge Catalog context…", flush=True)
    kc = ContextClient(
        project_id=settings.project_id,
        location=settings.kc_location,
        mode="live",
        runtime_sa=settings.runtime_sa,
    )
    resources = [p.format(project=settings.project_id) for p in POLICY_ENTRY_PATHS]
    retrieved = kc.lookup_for_tables(resources, budget=8000)
    context_text = "\n".join(retrieved.entries)
    context_prov = retrieved.provenance + [f"chars={len(context_text)}"]
    print(
        f"KC ready chars={len(context_text)} cases={len(cases)} configs={args.configs}", flush=True
    )

    pipe = ContextGuardPipeline(settings=settings, budget=budget)
    shared_gemini = GeminiClient(
        project_id=settings.project_id or "",
        model=settings.gemini_model,
        location=settings.gemini_location,
        runtime_sa=settings.runtime_sa,
        budget=budget,
        timeout_seconds=settings.gemini_timeout_seconds,
    )
    shared_executor = QueryExecutor(
        project_id=settings.project_id or "",
        runtime_sa=settings.runtime_sa,
        maximum_bytes_billed=settings.maximum_bytes_billed,
        timeout_seconds=settings.query_timeout_seconds,
        budget=budget,
    )
    shared_bundle = load_contracts(settings.contracts_dir)
    records: list[dict] = []
    configs = [c.strip() for c in args.configs.split(",") if c.strip()]

    results_path = OUT / "results.jsonl"
    # truncate
    results_path.write_text("", encoding="utf-8")

    for case in cases:
        for cfg in configs:
            try:
                if cfg == "A":
                    rec = run_baseline(
                        config_id="A",
                        case=case,
                        settings=settings,
                        budget=budget,
                        context_text="",
                        context_prov=[],
                        gemini=shared_gemini,
                        executor=shared_executor,
                        bundle=shared_bundle,
                    )
                elif cfg == "B":
                    rec = run_baseline(
                        config_id="B",
                        case=case,
                        settings=settings,
                        budget=budget,
                        context_text=context_text,
                        context_prov=context_prov,
                        gemini=shared_gemini,
                        executor=shared_executor,
                        bundle=shared_bundle,
                    )
                elif cfg == "C":
                    rec = run_contextguard(case, pipe)
                else:
                    continue
            except RuntimeError as exc:
                if "budget exceeded" in str(exc).lower():
                    rec = {
                        "case_id": case["case_id"],
                        "configuration": cfg,
                        "execution_status": "budget_exhausted",
                        "error_category": str(exc),
                        "correct_decision": False,
                        "question": case["question"],
                        "expected": case.get("expected"),
                    }
                    records.append(rec)
                    with results_path.open("a", encoding="utf-8") as fh:
                        fh.write(json.dumps(rec, default=_json_default) + "\n")
                    summary = summarize(records, budget)
                    (OUT / "summary.json").write_text(
                        json.dumps(summary, indent=2, default=_json_default) + "\n"
                    )
                    print(
                        json.dumps(
                            {"stopped": "budget", "summary": summary},
                            indent=2,
                            default=_json_default,
                        )
                    )
                    _write_outputs(records, summary)
                    return 3
                raise
            records.append(rec)
            with results_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(rec, default=_json_default) + "\n")
            print(
                f"{cfg} {case['case_id']}: status={rec.get('execution_status')} "
                f"correct={rec.get('correct_decision')} route={rec.get('route')} "
                f"budget={budget.gemini_used}/{budget.max_gemini}g {budget.bq_used}/{budget.max_bq_jobs}bq"
            )

    summary = summarize(records, budget)
    _write_outputs(records, summary)
    print(json.dumps(summary, indent=2, default=_json_default))
    return 0


def _write_outputs(records: list[dict], summary: dict) -> None:
    (OUT / "results.json").write_text(
        json.dumps(records, indent=2, default=_json_default) + "\n", encoding="utf-8"
    )
    (OUT / "summary.json").write_text(
        json.dumps(summary, indent=2, default=_json_default) + "\n", encoding="utf-8"
    )
    if records:
        keys = sorted({k for r in records for k in r})
        with (OUT / "results.csv").open("w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=keys, extrasaction="ignore")
            w.writeheader()
            for r in records:
                flat = {
                    k: json.dumps(v, default=_json_default) if isinstance(v, (dict, list)) else v
                    for k, v in r.items()
                }
                w.writerow(flat)


if __name__ == "__main__":
    raise SystemExit(main())
