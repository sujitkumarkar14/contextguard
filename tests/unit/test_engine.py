"""Unit tests: intent, access, validator, budget, pipeline fixtures."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from unittest.mock import patch

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def bundle():
    from contextguard.contract_loader import load_contracts

    return load_contracts(ROOT / "contracts")


def test_intent_identifies_activation() -> None:
    from contextguard.intent_resolver import resolve_intent

    intent = resolve_intent("How many studios activated in November 2026?")
    assert intent.metric_id == "studio_activation"
    assert intent.window_start == date(2026, 11, 1)
    assert intent.window_end == date(2026, 12, 1)
    assert not intent.unsupported
    assert not intent.needs_clarification


def test_intent_identifies_revenue_and_apps() -> None:
    from contextguard.intent_resolver import resolve_intent

    rev = resolve_intent("What was FitOps net revenue in November 2026?")
    assert rev.metric_id == "net_revenue"
    apps = resolve_intent("How many apps were published in November 2026?")
    assert apps.metric_id == "app_publication"


def test_intent_unsupported_metric() -> None:
    from contextguard.intent_resolver import resolve_intent

    intent = resolve_intent("What is the weather in November 2026?")
    assert intent.unsupported is True


def test_intent_ambiguous_dates_clarifies() -> None:
    from contextguard.intent_resolver import resolve_intent

    intent = resolve_intent("How many studios activated recently?")
    assert intent.needs_clarification is True
    assert intent.metric_id == "studio_activation"


def test_intent_explicit_policy_version() -> None:
    from contextguard.intent_resolver import resolve_intent

    intent = resolve_intent(
        "Using activation policy v1 only, how many studios activated in November 2026?"
    )
    assert intent.explicit_policy_version == "1"


def test_access_denies_missing_scope() -> None:
    from contextguard.access_guard import access_allowed, check_access
    from contextguard.models import CallerScope, ResolvedIntent

    scope = CallerScope(principal="x", access_scopes=[])
    intent = ResolvedIntent(
        metric_id="studio_activation",
        window_start=date(2026, 11, 1),
        window_end=date(2026, 12, 1),
    )
    checks = check_access(scope, intent)
    assert access_allowed(checks) is False


def test_budget_rejects_overrun() -> None:
    from contextguard.budget import ExecutionBudget

    b = ExecutionBudget(max_gemini=1, max_bq_jobs=1)
    b.consume_gemini(1)
    with pytest.raises(RuntimeError, match="Gemini budget"):
        b.consume_gemini(1)
    b.consume_bq(1)
    with pytest.raises(RuntimeError, match="BigQuery"):
        b.consume_bq(1)


def test_sql_rejects_unused_cte_payment(bundle) -> None:
    from contextguard.policy_resolver import resolve_contract
    from contextguard.sql_validator import validate_sql

    contract = resolve_contract(bundle, "studio_activation", as_of=date(2026, 11, 1))
    sql = """
    WITH unused_payment AS (
      SELECT tenant_id FROM fitops_secure.transactions
      WHERE txn_type = 'charge' AND status = 'succeeded'
    )
    SELECT COUNT(DISTINCT t.tenant_id)
    FROM fitops_secure.tenants t
    JOIN fitops_secure.onboarding_events e ON t.tenant_id = e.tenant_id
    WHERE t.account_type = 'production'
      AND DATE(e.event_ts) >= @start_date
      AND DATE(e.event_ts) < @end_date
    """
    result = validate_sql(sql, contract, allowed_datasets={"fitops_secure"})
    assert result.ok is False
    assert any("unused CTE" in r or "payment" in r for r in result.reasons)


def test_sql_rejects_drop_and_update(bundle) -> None:
    from contextguard.policy_resolver import resolve_contract
    from contextguard.sql_validator import validate_sql

    contract = resolve_contract(bundle, "net_revenue", as_of=date(2026, 11, 1))
    for sql in (
        "DROP TABLE fitops_secure.transactions",
        "UPDATE fitops_secure.transactions SET amount = 0",
        "INSERT INTO fitops_secure.transactions SELECT * FROM fitops_secure.transactions",
    ):
        result = validate_sql(sql, contract)
        assert result.ok is False, sql


def test_sql_rejects_unapproved_table(bundle) -> None:
    from contextguard.policy_resolver import resolve_contract
    from contextguard.sql_validator import validate_sql

    contract = resolve_contract(bundle, "net_revenue", as_of=date(2026, 11, 1))
    sql = """
    SELECT SUM(amount) FROM fitops_secure.secret_ledger txn
    JOIN fitops_secure.tenants t ON txn.tenant_id = t.tenant_id
    WHERE t.account_type = 'production'
      AND DATE(txn.txn_ts) >= @start_date AND DATE(txn.txn_ts) < @end_date
    """
    result = validate_sql(sql, contract, allowed_datasets={"fitops_secure"})
    assert result.ok is False
    assert any("unapproved table" in r for r in result.reasons)


def test_sql_accepts_revenue_with_window(bundle) -> None:
    from contextguard.policy_resolver import resolve_contract
    from contextguard.sql_validator import validate_sql

    contract = resolve_contract(bundle, "net_revenue", as_of=date(2026, 11, 1))
    sql = """
    SELECT SUM(CASE WHEN txn_type = 'charge' THEN amount ELSE -amount END)
    FROM fitops_secure.transactions txn
    JOIN fitops_secure.tenants t ON txn.tenant_id = t.tenant_id
    WHERE t.account_type = 'production'
      AND txn.status = 'succeeded'
      AND DATE(txn.txn_ts) >= @start_date
      AND DATE(txn.txn_ts) < @end_date
    """
    result = validate_sql(sql, contract, allowed_datasets={"fitops_secure"})
    assert result.ok is True, result.reasons


def test_canonical_render_activation_v2() -> None:
    from contextguard.canonical import render_canonical

    sql, params = render_canonical(
        "studio_activation",
        policy_version="2",
        project_id="demo-proj",
        dataset="fitops",
        start=date(2026, 11, 1),
        end=date(2026, 12, 1),
    )
    assert "demo-proj.fitops" in sql
    assert "charge" in sql.lower()
    assert params["start_date"] == date(2026, 11, 1)


def test_pipeline_abstains_unsupported_without_gemini() -> None:
    from contextguard.config import Settings
    from contextguard.pipeline import ContextGuardPipeline

    settings = Settings(
        project_id="demo-proj",
        context_mode="fixture",
        runtime_sa=None,
        max_gemini=0,
        max_bq_jobs=0,
    )
    with (
        patch("contextguard.pipeline.GeminiClient"),
        patch("contextguard.pipeline.QueryExecutor") as qe,
    ):
        qe.return_value.identity = "test"
        pipe = ContextGuardPipeline(settings=settings)
        result = pipe.ask("Tell me a joke about databases")
        assert result.abstained is True
        assert result.route.value == "abstained"


def test_pipeline_denies_unauthorized_scope() -> None:
    from contextguard.config import Settings
    from contextguard.models import CallerScope
    from contextguard.pipeline import ContextGuardPipeline

    settings = Settings(
        project_id="demo-proj",
        context_mode="fixture",
        max_gemini=0,
        max_bq_jobs=0,
    )
    with (
        patch("contextguard.pipeline.GeminiClient"),
        patch("contextguard.pipeline.QueryExecutor") as qe,
    ):
        qe.return_value.identity = "test"
        pipe = ContextGuardPipeline(settings=settings)
        with patch.object(pipe.context, "invalidate_cache") as inv:
            result = pipe.ask(
                "How many studios activated in November 2026?",
                scope=CallerScope(principal="x", access_scopes=[]),
            )
            inv.assert_called()
        assert result.execution_status == "denied"
        assert result.route.value == "rejected"
        assert result.repair_attempts == 0


def test_pipeline_canonical_when_model_empty(bundle) -> None:
    from contextguard.config import Settings
    from contextguard.models import ModelSqlProposal
    from contextguard.pipeline import ContextGuardPipeline

    settings = Settings(
        project_id="demo-proj",
        context_mode="fixture",
        max_gemini=5,
        max_bq_jobs=5,
    )
    with (
        patch("contextguard.pipeline.GeminiClient") as gc,
        patch("contextguard.pipeline.QueryExecutor") as qe,
    ):
        gc.return_value.propose_sql.return_value = ModelSqlProposal(proposed_sql=None, abstain=True)
        qe.return_value.identity = "runtime@demo"
        qe.return_value.dry_run.return_value = {"dry_run": True, "total_bytes_processed": 1000}
        qe.return_value.execute.return_value = (124, {"job_id": "j1", "identity": "runtime@demo"})
        pipe = ContextGuardPipeline(settings=settings)
        # Fixture knowledge includes activation_policy_v2 with payment wording
        result = pipe.ask("How many studios activated in November 2026?")
        assert result.execution_status == "ok"
        assert result.route.value == "canonical_fallback"
        assert result.answer == 124


def test_pipeline_model_error_does_not_canonical(bundle) -> None:
    from contextguard.config import Settings
    from contextguard.models import ModelSqlProposal
    from contextguard.pipeline import ContextGuardPipeline

    settings = Settings(
        project_id="demo-proj",
        context_mode="fixture",
        max_gemini=5,
        max_bq_jobs=5,
    )
    with (
        patch("contextguard.pipeline.GeminiClient") as gc,
        patch("contextguard.pipeline.QueryExecutor") as qe,
    ):
        gc.return_value.propose_sql.return_value = ModelSqlProposal(
            proposed_sql=None,
            abstain=True,
            clarification="model_error: DeadlineExceeded",
        )
        qe.return_value.identity = "runtime@demo"
        pipe = ContextGuardPipeline(settings=settings)
        result = pipe.ask("How many studios activated in November 2026?")
        assert result.abstained is True
        assert result.error_category == "infrastructure_failure"
        assert result.route.value == "abstained"
        qe.return_value.execute.assert_not_called()


def test_pipeline_empty_context_abstains(bundle) -> None:
    from contextguard.config import Settings
    from contextguard.context_client import RetrievedContext
    from contextguard.pipeline import ContextGuardPipeline

    settings = Settings(
        project_id="demo-proj",
        context_mode="fixture",
        max_gemini=5,
        max_bq_jobs=5,
    )
    with (
        patch("contextguard.pipeline.GeminiClient") as gc,
        patch("contextguard.pipeline.QueryExecutor") as qe,
    ):
        qe.return_value.identity = "runtime@demo"
        pipe = ContextGuardPipeline(settings=settings)
        pipe.context.lookup_for_tables = lambda *_a, **_k: RetrievedContext(  # type: ignore[method-assign]
            mode="fixture",
            project_id="demo-proj",
            location="us",
            entries=[],
            provenance=["mode=empty"],
        )
        result = pipe.ask("How many studios activated in November 2026?")
        assert result.abstained is True
        assert "missing Knowledge Catalog context content" in result.failure_reasons
        gc.return_value.propose_sql.assert_not_called()


def test_audit_sql_rejects_invalid(bundle) -> None:
    from contextguard.config import Settings
    from contextguard.pipeline import ContextGuardPipeline

    settings = Settings(project_id="demo-proj", context_mode="fixture")
    with (
        patch("contextguard.pipeline.GeminiClient"),
        patch("contextguard.pipeline.QueryExecutor") as qe,
    ):
        qe.return_value.identity = "test"
        pipe = ContextGuardPipeline(settings=settings)
        result = pipe.audit_sql(
            "DELETE FROM fitops_secure.tenants WHERE TRUE", metric_id="net_revenue"
        )
        assert result.failure_reasons
        assert any(not c.passed for c in result.validation_checks)
