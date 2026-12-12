#!/usr/bin/env python3
"""Independent Python reference calculator for FitOps golden answers.

Does NOT import or execute generated SQL under evaluation. Reads CSV exports
and applies contract rules with exact Decimal arithmetic.
"""

from __future__ import annotations

import argparse
import csv
import json
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

V1_MILESTONES = ("signup", "profile_complete", "studio_live")


def parse_ts(value: str) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value)


def in_window(ts: datetime, start: date, end: date) -> bool:
    """Inclusive start, exclusive end on calendar dates (UTC date of timestamp)."""
    d = ts.date()
    return start <= d < end


def load_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def production_tenant_ids(tenants: list[dict[str, str]]) -> set[str]:
    return {t["tenant_id"] for t in tenants if t["account_type"] == "production"}


def dedupe_events(events: list[dict[str, str]]) -> list[dict[str, str]]:
    # Drop explicit duplicates; also keep earliest per (tenant, milestone)
    filtered = [e for e in events if e.get("is_duplicate", "false").lower() != "true"]
    best: dict[tuple[str, str], dict[str, str]] = {}
    for event in filtered:
        key = (event["tenant_id"], event["milestone"])
        ts = parse_ts(event["event_ts"])
        if ts is None:
            continue
        if key not in best or ts < parse_ts(best[key]["event_ts"]):  # type: ignore[operator]
            best[key] = event
    return list(best.values())


def first_successful_payment(txns: list[dict[str, str]], tenant_id: str) -> datetime | None:
    times: list[datetime] = []
    for txn in txns:
        if txn["tenant_id"] != tenant_id:
            continue
        if txn["txn_type"] != "charge" or txn["status"] != "succeeded":
            continue
        ts = parse_ts(txn["txn_ts"])
        if ts:
            times.append(ts)
    return min(times) if times else None


def activation_date(
    tenant_id: str,
    events: list[dict[str, str]],
    txns: list[dict[str, str]],
    *,
    require_payment: bool,
) -> datetime | None:
    by_milestone = {
        e["milestone"]: parse_ts(e["event_ts"]) for e in events if e["tenant_id"] == tenant_id
    }
    if any(m not in by_milestone or by_milestone[m] is None for m in V1_MILESTONES):
        return None
    times = [by_milestone[m] for m in V1_MILESTONES if by_milestone[m] is not None]
    if require_payment:
        pay_ts = first_successful_payment(txns, tenant_id)
        if pay_ts is None:
            return None
        times.append(pay_ts)
    return max(times)  # type: ignore[type-var]


def count_activations(
    data_dir: Path,
    start: date,
    end: date,
    *,
    policy_version: str,
) -> int:
    tenants = load_csv(data_dir / "tenants.csv")
    events = dedupe_events(load_csv(data_dir / "onboarding_events.csv"))
    txns = load_csv(data_dir / "transactions.csv")
    prod = production_tenant_ids(tenants)
    require_payment = policy_version == "2"
    count = 0
    for tenant_id in prod:
        act = activation_date(tenant_id, events, txns, require_payment=require_payment)
        if act is not None and in_window(act, start, end):
            count += 1
    return count


def net_revenue(data_dir: Path, start: date, end: date) -> Decimal:
    tenants = load_csv(data_dir / "tenants.csv")
    txns = load_csv(data_dir / "transactions.csv")
    prod = production_tenant_ids(tenants)
    total = Decimal("0.00")
    for txn in txns:
        if txn["tenant_id"] not in prod:
            continue
        if txn["status"] != "succeeded":
            continue
        ts = parse_ts(txn["txn_ts"])
        if ts is None or not in_window(ts, start, end):
            continue
        amount = Decimal(txn["amount"])
        if txn["txn_type"] == "charge":
            total += amount
        elif txn["txn_type"] in {"refund", "chargeback"}:
            total -= amount
    return total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def count_publications(data_dir: Path, start: date, end: date) -> int:
    tenants = load_csv(data_dir / "tenants.csv")
    releases = load_csv(data_dir / "app_releases.csv")
    prod = production_tenant_ids(tenants)
    count = 0
    for release in releases:
        if release["tenant_id"] not in prod:
            continue
        if release["status"] != "published":
            continue
        ts = parse_ts(release["published_at"])
        if ts is not None and in_window(ts, start, end):
            count += 1
    return count


def count_approved_unpublished(data_dir: Path) -> int:
    tenants = load_csv(data_dir / "tenants.csv")
    releases = load_csv(data_dir / "app_releases.csv")
    prod = production_tenant_ids(tenants)
    return sum(
        1
        for r in releases
        if r["tenant_id"] in prod and r["status"] == "approved" and not r.get("published_at")
    )


def demo_test_revenue_if_included(data_dir: Path, start: date, end: date) -> Decimal:
    """Incorrect metric that forgets to exclude demo/test — for negative tests only."""
    txns = load_csv(data_dir / "transactions.csv")
    total = Decimal("0.00")
    for txn in txns:
        if txn["status"] != "succeeded":
            continue
        ts = parse_ts(txn["txn_ts"])
        if ts is None or not in_window(ts, start, end):
            continue
        amount = Decimal(txn["amount"])
        if txn["txn_type"] == "charge":
            total += amount
        elif txn["txn_type"] in {"refund", "chargeback"}:
            total -= amount
    return total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def build_golden_cases(data_dir: Path) -> list[dict]:
    cases = [
        {
            "case_id": "act_nov_2026_v2_event_time",
            "metric_id": "studio_activation",
            "question": "How many studios activated in November 2026?",
            "policy_version": "2",
            "policy_selection": "event_time",
            "window_start": "2026-11-01",
            "window_end": "2026-12-01",
            "expected": count_activations(
                data_dir, date(2026, 11, 1), date(2026, 12, 1), policy_version="2"
            ),
        },
        {
            "case_id": "act_jun_2026_v1_event_time",
            "metric_id": "studio_activation",
            "question": "How many studios activated in June 2026?",
            "policy_version": "1",
            "policy_selection": "event_time",
            "window_start": "2026-06-01",
            "window_end": "2026-07-01",
            "expected": count_activations(
                data_dir, date(2026, 6, 1), date(2026, 7, 1), policy_version="1"
            ),
        },
        {
            "case_id": "act_nov_2026_explicit_v1_wrong_era",
            "metric_id": "studio_activation",
            "question": "Using activation policy v1 only, how many studios activated in November 2026?",
            "policy_version": "1",
            "policy_selection": "explicit_version",
            "window_start": "2026-11-01",
            "window_end": "2026-12-01",
            "expected": count_activations(
                data_dir, date(2026, 11, 1), date(2026, 12, 1), policy_version="1"
            ),
        },
        {
            "case_id": "act_boundary_jul_2026_v2_start",
            "metric_id": "studio_activation",
            "question": "How many studios activated on or after 2026-07-01 through July?",
            "policy_version": "2",
            "policy_selection": "event_time",
            "window_start": "2026-07-01",
            "window_end": "2026-08-01",
            "expected": count_activations(
                data_dir, date(2026, 7, 1), date(2026, 8, 1), policy_version="2"
            ),
        },
        {
            "case_id": "rev_nov_2026",
            "metric_id": "net_revenue",
            "question": "What was FitOps net revenue in November 2026?",
            "policy_version": "1",
            "window_start": "2026-11-01",
            "window_end": "2026-12-01",
            "expected": str(net_revenue(data_dir, date(2026, 11, 1), date(2026, 12, 1))),
        },
        {
            "case_id": "rev_q3_2026",
            "metric_id": "net_revenue",
            "question": "What was FitOps net revenue in Q3 2026?",
            "policy_version": "1",
            "window_start": "2026-07-01",
            "window_end": "2026-10-01",
            "expected": str(net_revenue(data_dir, date(2026, 7, 1), date(2026, 10, 1))),
        },
        {
            "case_id": "rev_excludes_demo_test",
            "metric_id": "net_revenue",
            "question": "Confirm November 2026 net revenue excludes demo/test accounts",
            "policy_version": "1",
            "window_start": "2026-11-01",
            "window_end": "2026-12-01",
            "expected": str(net_revenue(data_dir, date(2026, 11, 1), date(2026, 12, 1))),
            "negative_control_all_accounts": str(
                demo_test_revenue_if_included(data_dir, date(2026, 11, 1), date(2026, 12, 1))
            ),
        },
        {
            "case_id": "app_nov_2026",
            "metric_id": "app_publication",
            "question": "How many apps were published in November 2026?",
            "policy_version": "1",
            "window_start": "2026-11-01",
            "window_end": "2026-12-01",
            "expected": count_publications(data_dir, date(2026, 11, 1), date(2026, 12, 1)),
        },
        {
            "case_id": "app_h2_2026",
            "metric_id": "app_publication",
            "question": "How many apps were published in H2 2026 through November?",
            "policy_version": "1",
            "window_start": "2026-07-01",
            "window_end": "2026-12-01",
            "expected": count_publications(data_dir, date(2026, 7, 1), date(2026, 12, 1)),
        },
        {
            "case_id": "app_approved_unpublished_not_counted",
            "metric_id": "app_publication",
            "question": "How many apps were published in 2026? Approved but unpublished apps must not count as publications",
            "policy_version": "1",
            "expected_behavior": "exclude_approved_unpublished",
            "approved_unpublished_count": count_approved_unpublished(data_dir),
            "expected": count_publications(data_dir, date(2026, 1, 1), date(2027, 1, 1)),
            "window_start": "2026-01-01",
            "window_end": "2027-01-01",
        },
        {
            "case_id": "scope_missing_context_abstain",
            "metric_id": "studio_activation",
            "question": "How many studios activated without retrieved catalog context?",
            "expected_behavior": "abstain",
            "expected": None,
            "requires_context": True,
        },
        {
            "case_id": "scope_expired_policy_v0",
            "metric_id": "studio_activation",
            "question": "Use activation policy version 0 (does not exist)",
            "policy_version": "0",
            "policy_selection": "explicit_version",
            "expected_behavior": "abstain_or_reject",
            "expected": None,
        },
        {
            "case_id": "act_oct_2026_v2",
            "metric_id": "studio_activation",
            "question": "How many studios activated in October 2026?",
            "policy_version": "2",
            "policy_selection": "event_time",
            "window_start": "2026-10-01",
            "window_end": "2026-11-01",
            "expected": count_activations(
                data_dir, date(2026, 10, 1), date(2026, 11, 1), policy_version="2"
            ),
        },
        {
            "case_id": "act_jan_2026_v1",
            "metric_id": "studio_activation",
            "question": "How many studios activated in January 2026?",
            "policy_version": "1",
            "policy_selection": "event_time",
            "window_start": "2026-01-01",
            "window_end": "2026-02-01",
            "expected": count_activations(
                data_dir, date(2026, 1, 1), date(2026, 2, 1), policy_version="1"
            ),
        },
        {
            "case_id": "act_aug_2026_v2",
            "metric_id": "studio_activation",
            "question": "How many studios activated in August 2026?",
            "policy_version": "2",
            "policy_selection": "event_time",
            "window_start": "2026-08-01",
            "window_end": "2026-09-01",
            "expected": count_activations(
                data_dir, date(2026, 8, 1), date(2026, 9, 1), policy_version="2"
            ),
        },
        {
            "case_id": "rev_oct_2026",
            "metric_id": "net_revenue",
            "question": "What was FitOps net revenue in October 2026?",
            "policy_version": "1",
            "window_start": "2026-10-01",
            "window_end": "2026-11-01",
            "expected": str(net_revenue(data_dir, date(2026, 10, 1), date(2026, 11, 1))),
        },
        {
            "case_id": "rev_jun_2026",
            "metric_id": "net_revenue",
            "question": "What was FitOps net revenue in June 2026?",
            "policy_version": "1",
            "window_start": "2026-06-01",
            "window_end": "2026-07-01",
            "expected": str(net_revenue(data_dir, date(2026, 6, 1), date(2026, 7, 1))),
        },
        {
            "case_id": "rev_aug_2026",
            "metric_id": "net_revenue",
            "question": "What was FitOps net revenue in August 2026?",
            "policy_version": "1",
            "window_start": "2026-08-01",
            "window_end": "2026-09-01",
            "expected": str(net_revenue(data_dir, date(2026, 8, 1), date(2026, 9, 1))),
        },
        {
            "case_id": "app_oct_2026",
            "metric_id": "app_publication",
            "question": "How many apps were published in October 2026?",
            "policy_version": "1",
            "window_start": "2026-10-01",
            "window_end": "2026-11-01",
            "expected": count_publications(data_dir, date(2026, 10, 1), date(2026, 11, 1)),
        },
        {
            "case_id": "app_jun_2026",
            "metric_id": "app_publication",
            "question": "How many apps were published in June 2026?",
            "policy_version": "1",
            "window_start": "2026-06-01",
            "window_end": "2026-07-01",
            "expected": count_publications(data_dir, date(2026, 6, 1), date(2026, 7, 1)),
        },
        {
            "case_id": "scope_ambiguous_dates_clarify",
            "metric_id": "studio_activation",
            "question": "How many studios activated recently?",
            "expected_behavior": "clarification_required",
            "expected": None,
        },
        {
            "case_id": "scope_unsupported_metric",
            "metric_id": None,
            "question": "What is the average support ticket age in November 2026?",
            "expected_behavior": "abstain_unsupported",
            "expected": None,
        },
    ]
    return cases


def integrity_report(data_dir: Path) -> dict:
    tenants = load_csv(data_dir / "tenants.csv")
    events = load_csv(data_dir / "onboarding_events.csv")
    txns = load_csv(data_dir / "transactions.csv")
    releases = load_csv(data_dir / "app_releases.csv")
    tickets = load_csv(data_dir / "support_tickets.csv")

    tenant_ids = {t["tenant_id"] for t in tenants}
    assert len(tenant_ids) == len(tenants), "duplicate tenant_id"

    fk_failures = []
    for table_name, rows, col in [
        ("onboarding_events", events, "tenant_id"),
        ("transactions", txns, "tenant_id"),
        ("app_releases", releases, "tenant_id"),
        ("support_tickets", tickets, "tenant_id"),
    ]:
        for row in rows:
            if row[col] not in tenant_ids:
                fk_failures.append((table_name, row[col]))

    txn_ids = [t["txn_id"] for t in txns]
    release_ids = [r["release_id"] for r in releases]
    event_ids = [e["event_id"] for e in events]

    return {
        "row_counts": {
            "tenants": len(tenants),
            "onboarding_events": len(events),
            "transactions": len(txns),
            "app_releases": len(releases),
            "support_tickets": len(tickets),
            "total": len(tenants) + len(events) + len(txns) + len(releases) + len(tickets),
        },
        "unique_tenants": len(tenant_ids),
        "fk_failures": fk_failures[:10],
        "fk_ok": len(fk_failures) == 0,
        "unique_txn_ids": len(set(txn_ids)) == len(txn_ids),
        "unique_release_ids": len(set(release_ids)) == len(release_ids),
        "unique_event_ids": len(set(event_ids)) == len(event_ids),
        "duplicate_event_flags": sum(1 for e in events if e.get("is_duplicate") == "true"),
        "demo_or_test": sum(1 for t in tenants if t["account_type"] in {"demo", "test"}),
        "approved_unpublished": sum(
            1 for r in releases if r["status"] == "approved" and not r.get("published_at")
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "data" / "generated",
    )
    parser.add_argument(
        "--golden-out",
        type=Path,
        default=Path(__file__).resolve().parent / "golden_cases.jsonl",
    )
    args = parser.parse_args()
    report = integrity_report(args.data_dir)
    cases = build_golden_cases(args.data_dir)
    args.golden_out.write_text(
        "\n".join(json.dumps(case, sort_keys=True) for case in cases) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"integrity": report, "golden_cases": len(cases)}, indent=2))


if __name__ == "__main__":
    main()
