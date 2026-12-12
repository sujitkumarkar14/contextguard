"""Contract validation, deterministic data integrity, reference goldens."""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "data" / "generated"
CONTRACTS_DIR = ROOT / "contracts"


@pytest.fixture(scope="module")
def generated_data() -> Path:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "data" / "generate_synthetic_data.py"),
            "--output-dir",
            str(DATA_DIR),
            "--tenants",
            "650",
            "--seed",
            "20261211",
        ],
        check=False,
        capture_output=True,
        text=True,
        cwd=str(ROOT),
    )
    assert result.returncode == 0, result.stderr or result.stdout
    return DATA_DIR


@pytest.fixture(scope="module")
def golden_cases(generated_data: Path, tmp_path_factory: pytest.TempPathFactory) -> list[dict]:
    # Never overwrite the committed eval/golden_cases.jsonl during unit tests.
    out = tmp_path_factory.mktemp("goldens") / "golden_cases.jsonl"
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "eval" / "reference_calculator.py"),
            "--data-dir",
            str(generated_data),
            "--golden-out",
            str(out),
        ],
        check=False,
        capture_output=True,
        text=True,
        cwd=str(ROOT),
        env={
            **dict(**{k: v for k, v in __import__("os").environ.items()}),
            "PYTHONPATH": str(ROOT / "src"),
        },
    )
    assert result.returncode == 0, result.stderr or result.stdout
    lines = out.read_text(encoding="utf-8").strip().splitlines()
    return [json.loads(line) for line in lines]


def test_contracts_load_and_validate() -> None:
    sys.path.insert(0, str(ROOT / "src"))
    from contextguard.contract_loader import get_contract, load_contracts

    bundle = load_contracts(CONTRACTS_DIR)
    metric_ids = {c.metric_id for c in bundle.contracts}
    assert {"studio_activation", "net_revenue", "app_publication"} <= metric_ids
    v1 = get_contract(bundle, "studio_activation", policy_version="1")
    v2 = get_contract(bundle, "studio_activation", policy_version="2")
    assert v1.requires_successful_first_payment is False
    assert v2.requires_successful_first_payment is True
    assert get_contract(bundle, "studio_activation", as_of=date(2026, 6, 15)).policy_version == "1"
    assert get_contract(bundle, "studio_activation", as_of=date(2026, 11, 15)).policy_version == "2"


def test_overlapping_event_time_policies_rejected(tmp_path: Path) -> None:
    sys.path.insert(0, str(ROOT / "src"))
    from pydantic import ValidationError

    from contextguard.models import BusinessContract, ContractBundle

    base = {
        "metric_id": "studio_activation",
        "policy_id": "fitops-activation-policy",
        "description": "x",
        "source_tables": ["tenants"],
        "allowed_columns": {"tenants": ["tenant_id"]},
        "required_conditions": ["x"],
        "aggregation": {"function": "count", "measure": "tenant_id"},
        "null_duplicate_handling": {},
        "reporting_window": {"field": "activation_date"},
        "access": {},
        "policy_selection_mode": "event_time",
    }
    left = BusinessContract(
        **base,
        policy_version="1",
        effective_start=date(2026, 1, 1),
        effective_end=date(2026, 8, 1),
    )
    right = BusinessContract(
        **base,
        policy_version="2",
        effective_start=date(2026, 7, 1),
        effective_end=None,
    )
    with pytest.raises(ValidationError):
        ContractBundle(contracts=[left, right])


def test_deterministic_regeneration(generated_data: Path, tmp_path: Path) -> None:
    out_a = tmp_path / "a"
    out_b = tmp_path / "b"
    for out in (out_a, out_b):
        result = subprocess.run(
            [
                sys.executable,
                str(ROOT / "data" / "generate_synthetic_data.py"),
                "--output-dir",
                str(out),
                "--tenants",
                "650",
                "--seed",
                "20261211",
            ],
            check=False,
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, result.stderr
    for name in (
        "tenants.csv",
        "onboarding_events.csv",
        "transactions.csv",
        "app_releases.csv",
        "support_tickets.csv",
    ):
        assert (out_a / name).read_text(encoding="utf-8") == (out_b / name).read_text(
            encoding="utf-8"
        )


def test_relational_integrity(generated_data: Path) -> None:
    sys.path.insert(0, str(ROOT / "eval"))
    import reference_calculator as ref

    report = ref.integrity_report(generated_data)
    assert report["fk_ok"] is True
    assert report["unique_txn_ids"] is True
    assert report["unique_release_ids"] is True
    assert report["unique_event_ids"] is True
    assert report["row_counts"]["total"] >= 5000
    assert report["demo_or_test"] > 0
    assert report["duplicate_event_flags"] > 0
    assert report["approved_unpublished"] > 0


def test_semantic_traps_present(generated_data: Path) -> None:
    import csv

    tenants = list(csv.DictReader((generated_data / "tenants.csv").open()))
    events = list(csv.DictReader((generated_data / "onboarding_events.csv").open()))
    txns = list(csv.DictReader((generated_data / "transactions.csv").open()))
    releases = list(csv.DictReader((generated_data / "app_releases.csv").open()))

    assert any(t["account_type"] == "demo" for t in tenants)
    assert any(t["status_cd"] for t in tenants)
    assert any(e["is_duplicate"] == "true" for e in events)
    assert any(r["status"] == "approved" and not r["published_at"] for r in releases)
    assert any(t["txn_type"] == "refund" for t in txns)
    assert any(t["txn_type"] == "chargeback" for t in txns)


def test_golden_cases_independent_and_nonzero(golden_cases: list[dict]) -> None:
    assert len(golden_cases) >= 10
    metrics = {c["metric_id"] for c in golden_cases}
    assert {"studio_activation", "net_revenue", "app_publication"} <= metrics
    nov_v2 = next(c for c in golden_cases if c["case_id"] == "act_nov_2026_v2_event_time")
    nov_v1 = next(c for c in golden_cases if c["case_id"] == "act_nov_2026_explicit_v1_wrong_era")
    assert isinstance(nov_v2["expected"], int)
    assert nov_v2["expected"] > 0
    # v1 without payment requirement should be >= v2 for same window
    assert nov_v1["expected"] >= nov_v2["expected"]
    rev = next(c for c in golden_cases if c["case_id"] == "rev_nov_2026")
    assert Decimal(rev["expected"]) != Decimal(0)
    abstain = next(c for c in golden_cases if c["case_id"] == "scope_missing_context_abstain")
    assert abstain["expected_behavior"] == "abstain"
    demo = next(c for c in golden_cases if c["case_id"] == "rev_excludes_demo_test")
    assert Decimal(demo["negative_control_all_accounts"]) >= Decimal(demo["expected"])


def test_reference_matches_recomputation(generated_data: Path, golden_cases: list[dict]) -> None:
    sys.path.insert(0, str(ROOT / "eval"))
    import reference_calculator as ref

    for case in golden_cases:
        if case.get("expected") is None:
            continue
        if "window_start" not in case or "window_end" not in case:
            continue
        start = date.fromisoformat(case["window_start"])
        end = date.fromisoformat(case["window_end"])
        if case["metric_id"] == "studio_activation" and case.get("policy_version") not in {
            None,
            "0",
        }:
            value = ref.count_activations(
                generated_data, start, end, policy_version=case["policy_version"]
            )
            assert value == case["expected"]
        elif case["metric_id"] == "net_revenue":
            value = ref.net_revenue(generated_data, start, end)
            assert str(value) == case["expected"]
        elif case["metric_id"] == "app_publication":
            value = ref.count_publications(generated_data, start, end)
            assert value == case["expected"]
