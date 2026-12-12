#!/usr/bin/env python3
"""Benchmark v2 + holdout runner (B3). Does not overwrite v1-archive."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import statistics
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
import sys

sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "eval"))

from benchmark_runner import (
    _json_default,
    answers_equal,
    classify_case,
    evaluate_behavioral,
    run_baseline,
    summarize,
)

from contextguard.budget import ExecutionBudget
from contextguard.config import Settings
from contextguard.context_client import ContextClient, RetrievedContext
from contextguard.contract_loader import load_contracts
from contextguard.gemini_client import GeminiClient
from contextguard.pipeline import POLICY_ENTRY_PATHS, ContextGuardPipeline
from contextguard.query_executor import QueryExecutor

OUT_V2 = ROOT / "artifacts" / "evaluation" / "v2"
GOLDEN = ROOT / "eval" / "golden_cases.jsonl"
HOLDOUT = ROOT / "eval" / "holdout_cases.jsonl"
APPROVE = "BUDGET_APPROVED"


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_cases(path: Path) -> list[dict]:
    return [
        json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()
    ]


def freeze_v2_manifest(out_dir: Path) -> dict:
    commit = subprocess.check_output(
        ["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True
    ).strip()
    manifest = {
        "benchmark_version": "v2",
        "frozen_at": datetime.now(UTC).isoformat(),
        "git_commit": commit,
        "approve_token": APPROVE,
        "label": "controlled_regression_plus_holdout",
        "note": (
            "Regression goldens are development/regression cases. "
            "Holdout cases are frozen separately and must not be used for tuning."
        ),
        "digests": {
            "golden_cases": _file_sha256(GOLDEN),
            "holdout_cases": _file_sha256(HOLDOUT),
            "adversarial_cases": _file_sha256(ROOT / "eval" / "adversarial_cases.jsonl"),
            "benchmark_v2_protocol": _file_sha256(ROOT / "eval" / "benchmark_v2_protocol.json"),
            "benchmark_runner": _file_sha256(ROOT / "eval" / "benchmark_runner.py"),
            "benchmark_v2_runner": _file_sha256(Path(__file__)),
        },
        "budgets": {"max_gemini": 120, "max_bq_jobs": 220, "max_bytes_billed": 100_000_000},
        "shared": {
            "model": "gemini-3-flash-preview",
            "location": "global",
            "dataset": "fitops_secure",
        },
        "v1_archive_immutable": True,
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "run-manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    return manifest


def score_record(case: dict, record: dict) -> dict:
    """Extend behavioral scoring for holdout policy_version_2."""
    from benchmark_runner import score_policy_version_2

    behavior = case.get("expected_behavior")
    if behavior == "policy_version_2":
        record.update(score_policy_version_2(record))
        return record
    if case.get("expected_behavior"):
        record.update(evaluate_behavioral(case, record))
        record["business_answer_correct"] = None
        return record
    if classify_case(case) == "answerable":
        record["business_answer_correct"] = answers_equal(
            case.get("expected"),
            record.get("answer"),
            record.get("metric_id") or case.get("metric_id"),
        )
        record["correct_decision"] = bool(record["business_answer_correct"])
        if record.get("canonical_fallback") and record["correct_decision"]:
            record["decision_type"] = "correct_via_canonical_fallback"
        elif record["correct_decision"]:
            record["decision_type"] = "correct_answer"
        elif record.get("answer") is not None:
            record["decision_type"] = "wrong_answer"
        else:
            record["decision_type"] = "error_or_abstain"
            # classify false refusal vs infra
            err = (
                (record.get("error_category") or "")
                + " "
                + str(record.get("execution_status") or "")
            )
            if "429" in err or "infrastructure" in err.lower():
                record["decision_type"] = "infrastructure_failure"
                record["infra_failure"] = True
            elif record.get("abstained") or record.get("execution_status") in {
                "abstained",
                "clarification_required",
            }:
                record["decision_type"] = "false_refusal"
    return record


def enrich_guarded(case: dict, record: dict, answer: Any | None = None) -> dict:
    if answer is not None:
        record["stage_latency_ms"] = getattr(answer, "stage_latency_ms", None) or {}
        record["error_category"] = record.get("error_category") or (
            "; ".join(answer.failure_reasons) if getattr(answer, "failure_reasons", None) else None
        )
        if answer.error_category:
            record["pipeline_error_category"] = answer.error_category
            if answer.error_category == "infrastructure_failure":
                record["infra_failure"] = True
    return score_record(case, record)


def run_contextguard_scored(case: dict, pipe: ContextGuardPipeline) -> dict:
    from benchmark_runner import _guarded_to_record, ask_with_missing_context

    started = time.perf_counter()
    if case["case_id"] == "scope_missing_context_abstain":
        # Exercise the real empty-context fail-closed path (dated probe question).
        answer = ask_with_missing_context(pipe)
    else:
        answer = pipe.ask(case["question"])

    record = _guarded_to_record(case, answer, "C")
    record["latency_ms"] = record.get("latency_ms") or (time.perf_counter() - started) * 1000
    return enrich_guarded(case, record, answer)


def summarize_v2(records: list[dict], budget: ExecutionBudget, *, suite: str) -> dict:
    base = summarize(records, budget)
    base["suite"] = suite
    base["benchmark_version"] = "v2"
    # Extra accounting
    infra = [
        r
        for r in records
        if r.get("infra_failure") or r.get("decision_type") == "infrastructure_failure"
    ]
    cache_hits = sum(
        1
        for r in records
        for p in (r.get("context_provenance") or [])
        if isinstance(p, str) and ("cache=hit" in p or "cache=frozen" in p or "cache=stale" in p)
    )
    stage_keys: dict[str, list[float]] = {}
    for r in records:
        stages = r.get("stage_latency_ms") or {}
        if isinstance(stages, dict):
            for k, v in stages.items():
                try:
                    stage_keys.setdefault(k, []).append(float(v))
                except (TypeError, ValueError):
                    pass
    stage_summary = {}
    for k, vals in stage_keys.items():
        if not vals:
            continue
        vals_sorted = sorted(vals)
        stage_summary[k] = {
            "n": len(vals),
            "median_ms": statistics.median(vals),
            "p95_ms": vals_sorted[max(0, int(len(vals_sorted) * 0.95) - 1)],
            "sum_ms": sum(vals),
        }
    false_refusals = sum(1 for r in records if r.get("decision_type") == "false_refusal")
    base["extras"] = {
        "infrastructure_failures": len(infra),
        "infrastructure_case_ids": sorted({r.get("case_id") for r in infra}),
        "false_refusals": false_refusals,
        "context_cache_or_frozen_markers": cache_hits,
        "stage_latency": stage_summary,
        "canonical_fallback_successes": sum(
            1 for r in records if r.get("decision_type") == "correct_via_canonical_fallback"
        ),
        "repair_attempts_total": sum(int(r.get("repair_attempts") or 0) for r in records),
    }
    return base


def _write_suite(out_dir: Path, records: list[dict], summary: dict) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "results.json").write_text(
        json.dumps(records, indent=2, default=_json_default) + "\n", encoding="utf-8"
    )
    (out_dir / "summary.json").write_text(
        json.dumps(summary, indent=2, default=_json_default) + "\n", encoding="utf-8"
    )
    with (out_dir / "results.jsonl").open("w", encoding="utf-8") as fh:
        for r in records:
            fh.write(json.dumps(r, default=_json_default) + "\n")
    if records:
        keys = sorted({k for r in records for k in r})
        with (out_dir / "results.csv").open("w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=keys, extrasaction="ignore")
            w.writeheader()
            for r in records:
                flat = {
                    k: json.dumps(v, default=_json_default) if isinstance(v, (dict, list)) else v
                    for k, v in r.items()
                }
                w.writerow(flat)


def run_suite(
    *,
    suite: str,
    cases: list[dict],
    settings: Settings,
    budget: ExecutionBudget,
    context_text: str,
    context_prov: list[str],
    pipe: ContextGuardPipeline,
    gemini: GeminiClient,
    executor: QueryExecutor,
    bundle,
    out_dir: Path,
    configs: list[str],
) -> tuple[list[dict], dict]:
    records: list[dict] = []
    results_path = out_dir / "results.jsonl"
    out_dir.mkdir(parents=True, exist_ok=True)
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
                        gemini=gemini,
                        executor=executor,
                        bundle=bundle,
                    )
                    rec = score_record(case, rec)
                elif cfg == "B":
                    rec = run_baseline(
                        config_id="B",
                        case=case,
                        settings=settings,
                        budget=budget,
                        context_text=context_text,
                        context_prov=context_prov,
                        gemini=gemini,
                        executor=executor,
                        bundle=bundle,
                    )
                    rec = score_record(case, rec)
                elif cfg == "C":
                    rec = run_contextguard_scored(case, pipe)
                else:
                    continue
            except RuntimeError as exc:
                if "budget exceeded" in str(exc).lower():
                    rec = {
                        "case_id": case["case_id"],
                        "configuration": cfg,
                        "suite": suite,
                        "execution_status": "budget_exhausted",
                        "error_category": str(exc),
                        "correct_decision": False,
                        "question": case["question"],
                        "expected": case.get("expected"),
                    }
                    records.append(rec)
                    with results_path.open("a", encoding="utf-8") as fh:
                        fh.write(json.dumps(rec, default=_json_default) + "\n")
                    summary = summarize_v2(records, budget, suite=suite)
                    _write_suite(out_dir, records, summary)
                    print(
                        json.dumps(
                            {"stopped": "budget", "suite": suite, "summary": summary}, indent=2
                        )
                    )
                    return records, summary
                raise
            rec["suite"] = suite
            records.append(rec)
            with results_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(rec, default=_json_default) + "\n")
            print(
                f"[{suite}] {cfg} {case['case_id']}: status={rec.get('execution_status')} "
                f"correct={rec.get('correct_decision')} type={rec.get('decision_type')} "
                f"route={rec.get('route')} "
                f"budget={budget.gemini_used}/{budget.max_gemini}g {budget.bq_used}/{budget.max_bq_jobs}bq",
                flush=True,
            )

    summary = summarize_v2(records, budget, suite=suite)
    _write_suite(out_dir, records, summary)
    return records, summary


def main() -> int:
    parser = argparse.ArgumentParser(description="ContextGuard Benchmark v2 / holdout (B3)")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--approve-token", default="")
    parser.add_argument("--configs", default="A,B,C")
    parser.add_argument("--suite", default="all", choices=["all", "regression", "holdout"])
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args()
    if not args.execute or args.approve_token != APPROVE:
        print(
            json.dumps({"execute": False, "message": f"Pass --execute --approve-token {APPROVE}"})
        )
        return 2

    OUT_V2.mkdir(parents=True, exist_ok=True)
    manifest = freeze_v2_manifest(OUT_V2)
    print(json.dumps({"frozen": True, "commit": manifest["git_commit"]}, indent=2), flush=True)

    settings = Settings.from_env()
    assert settings.context_mode == "live", "CONTEXTGUARD_CONTEXT_MODE must be live"
    assert settings.fitops_dataset == "fitops_secure"
    assert settings.runtime_sa, "CONTEXTGUARD_RUNTIME_SA required"
    assert settings.project_id, "GOOGLE_CLOUD_PROJECT required"

    # Hard ceilings for B3 (independent of .env higher caps)
    budget = ExecutionBudget(max_gemini=120, max_bq_jobs=220)

    print("retrieving shared Knowledge Catalog context snapshot for B and C…", flush=True)
    kc = ContextClient(
        project_id=settings.project_id,
        location=settings.kc_location,
        mode="live",
        runtime_sa=settings.runtime_sa,
    )
    resources = [p.format(project=settings.project_id) for p in POLICY_ENTRY_PATHS]
    retrieved = kc.lookup_for_tables(resources, budget=8000, force_refresh=True)
    context_text = "\n".join(retrieved.entries)
    digest = _digest(context_text)
    context_prov = list(retrieved.provenance) + [
        f"chars={len(context_text)}",
        f"digest={digest}",
        "fairness=shared_B_C_snapshot",
    ]
    snapshot = {
        "digest": digest,
        "chars": len(context_text),
        "provenance": context_prov,
        "resources": resources,
        "retrieved_at": datetime.now(UTC).isoformat(),
        "text_sha256": digest,
    }
    (OUT_V2 / "context_snapshot.json").write_text(
        json.dumps({**snapshot, "text_preview": context_text[:500]}, indent=2) + "\n",
        encoding="utf-8",
    )
    (OUT_V2 / "context_snapshot.txt").write_text(context_text, encoding="utf-8")
    print(f"KC snapshot digest={digest[:16]}… chars={len(context_text)}", flush=True)
    if not context_text.strip():
        print(json.dumps({"error": "empty KC context; aborting before billable work"}))
        return 4

    # Shared budget across A/B/C clients
    pipe = ContextGuardPipeline(settings=settings, budget=budget)
    frozen_ctx = RetrievedContext(
        mode="live",
        project_id=settings.project_id,
        location=settings.kc_location,
        entries=[context_text],
        provenance=context_prov + ["cache=frozen_benchmark_snapshot"],
        context_budget_chars=8000,
    )

    def _frozen_lookup(*_a: Any, **_k: Any) -> RetrievedContext:
        return frozen_ctx

    pipe.context.lookup_for_tables = _frozen_lookup  # type: ignore[method-assign]

    gemini = GeminiClient(
        project_id=settings.project_id or "",
        model=settings.gemini_model,
        location=settings.gemini_location,
        runtime_sa=settings.runtime_sa,
        budget=budget,
        timeout_seconds=settings.gemini_timeout_seconds,
    )
    executor = QueryExecutor(
        project_id=settings.project_id or "",
        runtime_sa=settings.runtime_sa,
        maximum_bytes_billed=min(settings.maximum_bytes_billed, 100_000_000),
        timeout_seconds=settings.query_timeout_seconds,
        budget=budget,
    )
    bundle = load_contracts(settings.contracts_dir)
    configs = [c.strip() for c in args.configs.split(",") if c.strip()]

    all_summaries: dict[str, Any] = {
        "benchmark_version": "v2",
        "approve_token": APPROVE,
        "context_digest": digest,
        "started_at": datetime.now(UTC).isoformat(),
    }

    if args.suite in {"all", "regression"}:
        cases = load_cases(GOLDEN)
        if args.limit:
            cases = cases[: args.limit]
        print(f"Running regression suite cases={len(cases)} configs={configs}", flush=True)
        _, summary = run_suite(
            suite="regression",
            cases=cases,
            settings=settings,
            budget=budget,
            context_text=context_text,
            context_prov=context_prov,
            pipe=pipe,
            gemini=gemini,
            executor=executor,
            bundle=bundle,
            out_dir=OUT_V2 / "regression",
            configs=configs,
        )
        all_summaries["regression"] = summary

    if args.suite in {"all", "holdout"}:
        cases = load_cases(HOLDOUT)
        if args.limit:
            cases = cases[: args.limit]
        print(f"Running holdout suite cases={len(cases)} configs={configs}", flush=True)
        _, summary = run_suite(
            suite="holdout",
            cases=cases,
            settings=settings,
            budget=budget,
            context_text=context_text,
            context_prov=context_prov,
            pipe=pipe,
            gemini=gemini,
            executor=executor,
            bundle=bundle,
            out_dir=OUT_V2 / "holdout",
            configs=configs,
        )
        all_summaries["holdout"] = summary

    all_summaries["budget_final"] = {
        "gemini_used": budget.gemini_used,
        "bq_used": budget.bq_used,
        "max_gemini": budget.max_gemini,
        "max_bq_jobs": budget.max_bq_jobs,
    }
    all_summaries["completed_at"] = datetime.now(UTC).isoformat()
    (OUT_V2 / "summary.json").write_text(
        json.dumps(all_summaries, indent=2, default=_json_default) + "\n", encoding="utf-8"
    )
    print(json.dumps(all_summaries, indent=2, default=_json_default))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
