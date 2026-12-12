#!/usr/bin/env python3
"""Deterministic FitOps synthetic dataset generator (stdlib only).

Fixed seed and fixed reference dates. Embeds deliberate semantic traps for
ContextGuard contract validation and evaluation.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

SEED = 20261211
REFERENCE_DATE = date(2026, 12, 1)
REGIONS = ["NA", "EU", "APAC", "LATAM"]
ACCOUNT_TYPES = ["production", "demo", "test"]
STATUS_CODES = ["A", "I", "P", "D"]  # ambiguous legacy: Active/Inactive/Pending/Disabled
MILESTONES = [
    "signup",
    "profile_complete",
    "first_class_scheduled",
    "studio_live",
    "payment_method_added",
]
REQUIRED_V1 = ["signup", "profile_complete", "studio_live"]


def dt(day: date, hour: int = 12, minute: int = 0) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute, 0)


def money(value: float | str | Decimal) -> str:
    return str(Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


@dataclass
class GenStats:
    tenants: int = 0
    onboarding_events: int = 0
    transactions: int = 0
    app_releases: int = 0
    support_tickets: int = 0
    duplicate_events: int = 0
    enabled_not_activated: int = 0
    demo_test: int = 0
    approved_unpublished: int = 0
    payment_after_cutoff_markers: int = 0


def write_csv(path: Path, fieldnames: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def generate(output_dir: Path, n_tenants: int = 650, seed: int = SEED) -> GenStats:
    rng = random.Random(seed)
    output_dir.mkdir(parents=True, exist_ok=True)
    stats = GenStats()

    tenants: list[dict] = []
    events: list[dict] = []
    txns: list[dict] = []
    releases: list[dict] = []
    tickets: list[dict] = []

    event_seq = 1
    txn_seq = 1
    release_seq = 1
    ticket_seq = 1

    # Deliberate cohort sizes for edge cases
    n_demo = max(20, n_tenants // 20)
    n_test = max(15, n_tenants // 25)
    n_enabled_not_activated = max(40, n_tenants // 12)
    n_missing_milestone = max(35, n_tenants // 15)
    _n_payment_after_nov = max(25, n_tenants // 20)
    n_v1_activated_nov = 80
    n_v2_activated_nov = 70
    n_approved_unpublished = 40

    for idx in range(1, n_tenants + 1):
        tenant_id = f"TNT-{idx:05d}"
        created = REFERENCE_DATE - timedelta(days=rng.randint(30, 400))
        account_type = "production"
        if idx <= n_demo:
            account_type = "demo"
            stats.demo_test += 1
        elif idx <= n_demo + n_test:
            account_type = "test"
            stats.demo_test += 1

        access_scope = rng.choice(["tenant_self", "region_na", "region_eu", "global_ops"])
        status_cd = rng.choice(STATUS_CODES)
        enabled_at = ""
        if rng.random() < 0.75 or account_type != "production":
            enabled_at = dt(created + timedelta(days=rng.randint(0, 14))).isoformat(sep=" ")

        tenants.append(
            {
                "tenant_id": tenant_id,
                "studio_name": f"Studio {idx}",
                "region": rng.choice(REGIONS),
                "account_type": account_type,
                "status_cd": status_cd,
                "created_at": dt(created, 9).isoformat(sep=" "),
                "enabled_at": enabled_at,
                "access_scope": access_scope,
            }
        )
        stats.tenants += 1

        # Baseline onboarding path
        signup_day = created
        profile_day = signup_day + timedelta(days=rng.randint(1, 7))
        class_day = profile_day + timedelta(days=rng.randint(1, 10))
        live_day = class_day + timedelta(days=rng.randint(1, 14))
        pay_method_day = live_day + timedelta(days=rng.randint(0, 5))

        cohort_events: list[tuple[str, datetime]] = [
            ("signup", dt(signup_day, 10)),
            ("profile_complete", dt(profile_day, 11)),
            ("first_class_scheduled", dt(class_day, 15)),
            ("studio_live", dt(live_day, 16)),
            ("payment_method_added", dt(pay_method_day, 17)),
        ]

        drop_milestones: set[str] = set()
        force_nov_v1 = False
        force_nov_v2 = False
        first_payment_day: date | None = None
        first_payment_ok = False

        if account_type == "production":
            if idx % 17 == 0 and stats.enabled_not_activated < n_enabled_not_activated:
                # Enabled but never completed studio_live
                drop_milestones.add("studio_live")
                if not enabled_at:
                    tenants[-1]["enabled_at"] = dt(created + timedelta(days=1)).isoformat(sep=" ")
                stats.enabled_not_activated += 1
            elif (
                idx % 19 == 0
                and stats.enabled_not_activated < n_missing_milestone + n_enabled_not_activated
            ):
                drop_milestones.add("profile_complete")
                stats.enabled_not_activated += 1
            elif 100 < idx <= 100 + n_v1_activated_nov:
                # Activate in November 2026 under v1 timeline (before Jul policy change for event)
                # Use activation (studio_live) in Nov 2026 — event-time policy v2 applies for Nov
                live_day = date(2026, 11, rng.randint(1, 25))
                signup_day = live_day - timedelta(days=20)
                profile_day = live_day - timedelta(days=12)
                class_day = live_day - timedelta(days=5)
                pay_method_day = live_day - timedelta(days=2)
                cohort_events = [
                    ("signup", dt(signup_day, 10)),
                    ("profile_complete", dt(profile_day, 11)),
                    ("first_class_scheduled", dt(class_day, 15)),
                    ("studio_live", dt(live_day, 16)),
                    ("payment_method_added", dt(pay_method_day, 17)),
                ]
                force_nov_v2 = True
                first_payment_day = live_day + timedelta(days=rng.randint(0, 3))
                first_payment_ok = True
            elif 100 + n_v1_activated_nov < idx <= 100 + n_v1_activated_nov + n_v2_activated_nov:
                live_day = date(2026, 11, rng.randint(1, 20))
                signup_day = live_day - timedelta(days=18)
                profile_day = live_day - timedelta(days=10)
                class_day = live_day - timedelta(days=4)
                pay_method_day = live_day - timedelta(days=1)
                cohort_events = [
                    ("signup", dt(signup_day, 10)),
                    ("profile_complete", dt(profile_day, 11)),
                    ("first_class_scheduled", dt(class_day, 15)),
                    ("studio_live", dt(live_day, 16)),
                    ("payment_method_added", dt(pay_method_day, 17)),
                ]
                force_nov_v2 = True
                # Payment after November cutoff (exclusive end Dec 1) — not activated in Nov under v2
                first_payment_day = date(2026, 12, rng.randint(1, 5))
                first_payment_ok = True
                stats.payment_after_cutoff_markers += 1
            elif 250 < idx <= 250 + 60:
                # Historical June 2026 activations (v1 event-time)
                live_day = date(2026, 6, rng.randint(1, 28))
                signup_day = live_day - timedelta(days=15)
                profile_day = live_day - timedelta(days=8)
                class_day = live_day - timedelta(days=3)
                pay_method_day = live_day + timedelta(days=2)
                cohort_events = [
                    ("signup", dt(signup_day, 10)),
                    ("profile_complete", dt(profile_day, 11)),
                    ("first_class_scheduled", dt(class_day, 15)),
                    ("studio_live", dt(live_day, 16)),
                    ("payment_method_added", dt(pay_method_day, 17)),
                ]
                force_nov_v1 = True
                first_payment_day = live_day + timedelta(days=rng.randint(5, 20))
                first_payment_ok = rng.random() < 0.7
            else:
                first_payment_day = live_day + timedelta(days=rng.randint(0, 10))
                first_payment_ok = rng.random() < 0.85

        for milestone, event_ts in cohort_events:
            if milestone in drop_milestones:
                continue
            event_id = f"EVT-{event_seq:06d}"
            event_seq += 1
            events.append(
                {
                    "event_id": event_id,
                    "tenant_id": tenant_id,
                    "milestone": milestone,
                    "event_ts": event_ts.isoformat(sep=" "),
                    "is_duplicate": "false",
                }
            )
            stats.onboarding_events += 1
            # Duplicate trap on ~3% of studio_live events
            if milestone == "studio_live" and rng.random() < 0.03:
                dup_id = f"EVT-{event_seq:06d}"
                event_seq += 1
                events.append(
                    {
                        "event_id": dup_id,
                        "tenant_id": tenant_id,
                        "milestone": milestone,
                        "event_ts": (event_ts + timedelta(minutes=5)).isoformat(sep=" "),
                        "is_duplicate": "true",
                    }
                )
                stats.onboarding_events += 1
                stats.duplicate_events += 1

        # Transactions
        if account_type == "production" and first_payment_day is not None:
            amount = money(rng.choice([49.00, 99.00, 149.00, 199.50, 29.99]))
            status = "succeeded" if first_payment_ok else rng.choice(["failed", "pending"])
            txns.append(
                {
                    "txn_id": f"TXN-{txn_seq:06d}",
                    "tenant_id": tenant_id,
                    "txn_type": "charge",
                    "amount": amount,
                    "currency": "USD",
                    "status": status,
                    "txn_ts": dt(first_payment_day, 13, rng.randint(0, 59)).isoformat(sep=" "),
                }
            )
            txn_seq += 1
            stats.transactions += 1

            # Additional charges / refunds / chargebacks in H2 2026
            for _ in range(rng.randint(0, 4)):
                day = date(2026, rng.randint(7, 11), rng.randint(1, 28))
                txn_type = rng.choices(
                    ["charge", "refund", "chargeback"],
                    weights=[0.8, 0.15, 0.05],
                    k=1,
                )[0]
                amt = money(rng.uniform(10, 200) if txn_type == "charge" else rng.uniform(5, 80))
                txns.append(
                    {
                        "txn_id": f"TXN-{txn_seq:06d}",
                        "tenant_id": tenant_id,
                        "txn_type": txn_type,
                        "amount": amt,
                        "currency": "USD",
                        "status": rng.choices(
                            ["succeeded", "failed", "pending"], weights=[0.9, 0.05, 0.05], k=1
                        )[0],
                        "txn_ts": dt(day, rng.randint(8, 20)).isoformat(sep=" "),
                    }
                )
                txn_seq += 1
                stats.transactions += 1
        elif account_type != "production" and rng.random() < 0.5:
            # Demo/test noise transactions that must be excluded by contracts
            txns.append(
                {
                    "txn_id": f"TXN-{txn_seq:06d}",
                    "tenant_id": tenant_id,
                    "txn_type": "charge",
                    "amount": money(1.00),
                    "currency": "USD",
                    "status": "succeeded",
                    "txn_ts": dt(date(2026, 11, 15), 12).isoformat(sep=" "),
                }
            )
            txn_seq += 1
            stats.transactions += 1

        # App releases
        if rng.random() < 0.55:
            approved = date(2026, rng.randint(5, 11), rng.randint(1, 28))
            status = "draft"
            published_at = ""
            approved_at = ""
            if rng.random() < 0.7:
                status = "approved"
                approved_at = dt(approved, 10).isoformat(sep=" ")
                if stats.approved_unpublished < n_approved_unpublished and rng.random() < 0.25:
                    status = "approved"
                    published_at = ""
                    stats.approved_unpublished += 1
                else:
                    status = "published"
                    pub_day = approved + timedelta(days=rng.randint(1, 10))
                    published_at = dt(pub_day, 11).isoformat(sep=" ")
            releases.append(
                {
                    "release_id": f"REL-{release_seq:06d}",
                    "tenant_id": tenant_id,
                    "app_name": f"fitops-app-{idx % 7}",
                    "status": status,
                    "approved_at": approved_at,
                    "published_at": published_at,
                }
            )
            release_seq += 1
            stats.app_releases += 1

        # Support tickets
        for _ in range(rng.randint(0, 3)):
            tickets.append(
                {
                    "ticket_id": f"TKT-{ticket_seq:06d}",
                    "tenant_id": tenant_id,
                    "category": rng.choice(
                        ["billing", "onboarding", "app_publish", "access", "other"]
                    ),
                    "status": rng.choice(["open", "pending", "resolved"]),
                    "created_at": dt(
                        created + timedelta(days=rng.randint(0, 200)),
                        rng.randint(9, 18),
                    ).isoformat(sep=" "),
                }
            )
            ticket_seq += 1
            stats.support_tickets += 1

        _ = force_nov_v1, force_nov_v2  # markers retained for readability / future tags

    write_csv(
        output_dir / "tenants.csv",
        [
            "tenant_id",
            "studio_name",
            "region",
            "account_type",
            "status_cd",
            "created_at",
            "enabled_at",
            "access_scope",
        ],
        tenants,
    )
    write_csv(
        output_dir / "onboarding_events.csv",
        ["event_id", "tenant_id", "milestone", "event_ts", "is_duplicate"],
        events,
    )
    write_csv(
        output_dir / "transactions.csv",
        ["txn_id", "tenant_id", "txn_type", "amount", "currency", "status", "txn_ts"],
        txns,
    )
    write_csv(
        output_dir / "app_releases.csv",
        ["release_id", "tenant_id", "app_name", "status", "approved_at", "published_at"],
        releases,
    )
    write_csv(
        output_dir / "support_tickets.csv",
        ["ticket_id", "tenant_id", "category", "status", "created_at"],
        tickets,
    )

    meta = {
        "seed": seed,
        "reference_date": REFERENCE_DATE.isoformat(),
        "n_tenants_requested": n_tenants,
        "stats": stats.__dict__,
        "total_records": (
            stats.tenants
            + stats.onboarding_events
            + stats.transactions
            + stats.app_releases
            + stats.support_tickets
        ),
    }
    (output_dir / "generation_meta.json").write_text(
        json.dumps(meta, indent=2) + "\n", encoding="utf-8"
    )
    return stats


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate FitOps synthetic CSVs")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path(__file__).resolve().parent / "generated",
    )
    parser.add_argument("--tenants", type=int, default=650)
    parser.add_argument("--seed", type=int, default=SEED)
    args = parser.parse_args()
    stats = generate(args.output_dir, n_tenants=args.tenants, seed=args.seed)
    total = (
        stats.tenants
        + stats.onboarding_events
        + stats.transactions
        + stats.app_releases
        + stats.support_tickets
    )
    print(f"Generated {total} rows across 5 tables into {args.output_dir}")
    print(json.dumps(stats.__dict__, indent=2))


if __name__ == "__main__":
    main()
