"""Evaluation protocol fairness checks (local)."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_v1_archive_immutable_manifest_present() -> None:
    manifest = ROOT / "artifacts" / "evaluation" / "v1-archive" / "IMMUTABLE_MANIFEST.json"
    assert manifest.is_file()
    data = json.loads(manifest.read_text(encoding="utf-8"))
    assert data["immutable"] is True
    assert data["benchmark_version"] == "v1"
    assert "results.json" in data["file_sha256"]


def test_v1_archive_checksums_match() -> None:
    import hashlib

    archive = ROOT / "artifacts" / "evaluation" / "v1-archive"
    data = json.loads((archive / "IMMUTABLE_MANIFEST.json").read_text(encoding="utf-8"))
    # Public sanitized copies rewrite checksums; private originals remain immutable.
    if data.get("sanitized_public_copy"):
        assert data.get("original_checksums_differ") is True
    for name, digest in data["file_sha256"].items():
        path = archive / name
        assert path.is_file(), name
        assert hashlib.sha256(path.read_bytes()).hexdigest() == digest


def test_holdout_cases_frozen_and_isolated() -> None:
    holdout = ROOT / "eval" / "holdout_cases.jsonl"
    goldens = ROOT / "eval" / "golden_cases.jsonl"
    assert holdout.is_file()
    h = [json.loads(line) for line in holdout.read_text().splitlines() if line.strip()]
    g_qs = {
        json.loads(line)["question"] for line in goldens.read_text().splitlines() if line.strip()
    }
    assert 6 <= len(h) <= 12
    for case in h:
        assert case.get("holdout") is True
        assert case["question"] not in g_qs


def test_benchmark_configs_a_without_kc() -> None:
    cfg = json.loads((ROOT / "eval" / "benchmark_configs.json").read_text(encoding="utf-8"))
    by_id = {c["id"]: c for c in cfg["configurations"]}
    assert by_id["A"]["knowledge_catalog"] is False
    assert by_id["B"]["knowledge_catalog"] is True
    assert by_id["C"]["knowledge_catalog"] is True
    assert by_id["C"]["contextguard_validation"] is True


def test_policy_version_2_requires_returned_answer_not_metadata() -> None:
    """Rejected/errored runs must not score correct from contract policy_version alone."""
    import sys

    sys.path.insert(0, str(ROOT / "eval"))
    from benchmark_runner import score_policy_version_2

    rejected = {
        "answer": None,
        "policy_version": "2",
        "execution_status": "rejected_safety",
        "route": "rejected",
        "abstained": True,
    }
    assert score_policy_version_2(rejected)["correct_decision"] is False

    errored = {
        "answer": None,
        "policy_version": "2",
        "execution_status": "execution_error",
        "route": "execution_error",
        "abstained": False,
    }
    assert score_policy_version_2(errored)["correct_decision"] is False

    ok = {
        "answer": {"policy_version": "2", "metric_id": "studio_activation"},
        "policy_version": "2",
        "execution_status": "ok",
        "route": "initial_proposal_accepted",
        "abstained": False,
    }
    assert score_policy_version_2(ok)["correct_decision"] is True
