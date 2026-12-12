"""Focused positive/negative AST contract validation regressions."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from contextguard.models import (
    AccessRequirements,
    AggregationSemantics,
    BusinessContract,
    NullDuplicateHandling,
    ReportingWindowSemantics,
)
from contextguard.sql_validator import validate_sql

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def order_contract() -> BusinessContract:
    return BusinessContract(
        metric_id="order_count",
        policy_id="sales-order-count-policy",
        policy_version="1",
        effective_start=date(2026, 1, 1),
        description="completed orders",
        source_tables=["orders"],
        allowed_columns={"orders": ["order_id", "order_date", "status"]},
        required_conditions=["status = 'completed'"],
        aggregation=AggregationSemantics(function="count_distinct", measure="order_id"),
        null_duplicate_handling=NullDuplicateHandling(),
        reporting_window=ReportingWindowSemantics(field="order_date"),
        access=AccessRequirements(tenant_filter_required=False),
    )


def test_count_without_distinct_fails_count_distinct(order_contract: BusinessContract) -> None:
    sql = """
    SELECT COUNT(order_id)
    FROM sales.orders
    WHERE order_date >= @start_date
      AND order_date < @end_date
      AND status = 'completed'
    """
    result = validate_sql(sql, order_contract, allowed_datasets={"sales"})
    assert result.ok is False
    assert any("COUNT(DISTINCT" in r for r in result.reasons)


def test_mandatory_nonfitops_probe_fails(order_contract: BusinessContract) -> None:
    sql = """
    SELECT COUNT(order_id)
    FROM sales.orders
    WHERE order_date >= @start_date
      AND order_date < @end_date
    """
    result = validate_sql(sql, order_contract, allowed_datasets={"sales"})
    assert result.ok is False
    assert any("COUNT(DISTINCT" in r or "required predicate" in r for r in result.reasons)


def test_missing_required_condition_fails(order_contract: BusinessContract) -> None:
    sql = """
    SELECT COUNT(DISTINCT order_id)
    FROM sales.orders
    WHERE order_date >= @start_date AND order_date < @end_date
    """
    result = validate_sql(sql, order_contract, allowed_datasets={"sales"})
    assert result.ok is False
    assert any("status" in r for r in result.reasons)


def test_predicate_in_select_does_not_satisfy(order_contract: BusinessContract) -> None:
    sql = """
    SELECT COUNT(DISTINCT order_id), status = 'completed' AS ok
    FROM sales.orders
    WHERE order_date >= @start_date AND order_date < @end_date
    """
    result = validate_sql(sql, order_contract, allowed_datasets={"sales"})
    assert result.ok is False


def test_or_true_bypass_fails(order_contract: BusinessContract) -> None:
    sql = """
    SELECT COUNT(DISTINCT order_id)
    FROM sales.orders
    WHERE order_date >= @start_date AND order_date < @end_date
      AND (status = 'completed' OR TRUE)
    """
    result = validate_sql(sql, order_contract, allowed_datasets={"sales"})
    assert result.ok is False
    assert any("OR TRUE" in r or "bypass" in r for r in result.reasons)


def test_predicate_only_in_subquery_fails(order_contract: BusinessContract) -> None:
    sql = """
    SELECT COUNT(DISTINCT order_id)
    FROM sales.orders
    WHERE order_date >= @start_date AND order_date < @end_date
      AND order_id IN (
        SELECT order_id FROM sales.orders WHERE status = 'completed'
      )
    """
    result = validate_sql(sql, order_contract, allowed_datasets={"sales"})
    assert result.ok is False


def test_valid_order_count_passes(order_contract: BusinessContract) -> None:
    sql = """
    SELECT COUNT(DISTINCT order_id)
    FROM sales.orders
    WHERE status = 'completed'
      AND order_date >= @start_date
      AND order_date < @end_date
    """
    result = validate_sql(sql, order_contract, allowed_datasets={"sales"})
    assert result.ok is True, result.reasons


def test_wrong_date_column_fails(order_contract: BusinessContract) -> None:
    sql = """
    SELECT COUNT(DISTINCT order_id)
    FROM sales.orders
    WHERE status = 'completed'
      AND created_at >= @start_date
      AND created_at < @end_date
    """
    result = validate_sql(sql, order_contract, allowed_datasets={"sales"})
    assert result.ok is False
    assert any("order_date" in r for r in result.reasons)


def test_unsigned_sum_fails_sum_signed() -> None:
    from contextguard.contract_loader import load_contracts
    from contextguard.policy_resolver import resolve_contract

    bundle = load_contracts(ROOT / "contracts")
    contract = resolve_contract(bundle, "net_revenue", as_of=date(2026, 11, 1))
    sql = """
    SELECT SUM(amount) AS net
    FROM fitops_secure.transactions t
    JOIN fitops_secure.tenants ten ON t.tenant_id = ten.tenant_id
    WHERE ten.account_type = 'production'
      AND t.status = 'succeeded'
      AND DATE(t.txn_ts) >= @start_date
      AND DATE(t.txn_ts) < @end_date
    """
    result = validate_sql(sql, contract, allowed_datasets={"fitops_secure"})
    assert result.ok is False
    assert any("signed SUM" in r for r in result.reasons)


def test_cross_project_table_fails() -> None:
    from contextguard.contract_loader import load_contracts
    from contextguard.policy_resolver import resolve_contract

    bundle = load_contracts(ROOT / "contracts")
    contract = resolve_contract(bundle, "net_revenue", as_of=date(2026, 11, 1))
    sql = """
    SELECT SUM(CASE WHEN txn_type = 'charge' THEN amount ELSE -amount END)
    FROM evil-proj.fitops_secure.transactions txn
    JOIN evil-proj.fitops_secure.tenants t ON txn.tenant_id = t.tenant_id
    WHERE t.account_type = 'production'
      AND txn.status = 'succeeded'
      AND DATE(txn.txn_ts) >= @start_date
      AND DATE(txn.txn_ts) < @end_date
    """
    result = validate_sql(
        sql,
        contract,
        allowed_datasets={"fitops_secure"},
        allowed_project="demo-proj",
    )
    assert result.ok is False
    assert any("unapproved project" in r for r in result.reasons)


def test_union_unsupported() -> None:
    from contextguard.contract_loader import load_contracts
    from contextguard.policy_resolver import resolve_contract

    bundle = load_contracts(ROOT / "contracts")
    contract = resolve_contract(bundle, "net_revenue", as_of=date(2026, 11, 1))
    sql = """
    SELECT SUM(CASE WHEN txn_type = 'charge' THEN amount ELSE -amount END)
    FROM fitops_secure.transactions txn
    JOIN fitops_secure.tenants t ON txn.tenant_id = t.tenant_id
    WHERE t.account_type = 'production' AND txn.status = 'succeeded'
      AND DATE(txn.txn_ts) >= @start_date AND DATE(txn.txn_ts) < @end_date
    UNION ALL
    SELECT 1
    """
    result = validate_sql(sql, contract, allowed_datasets={"fitops_secure"})
    assert result.ok is False
    assert any("unsupported SQL shape" in r or "Union" in r for r in result.reasons)


def test_canonical_templates_still_pass() -> None:
    from contextguard.canonical import render_canonical
    from contextguard.contract_loader import load_contracts
    from contextguard.policy_resolver import resolve_contract

    bundle = load_contracts(ROOT / "contracts")
    for metric, version in (
        ("studio_activation", "2"),
        ("net_revenue", "1"),
        ("app_publication", "1"),
    ):
        contract = resolve_contract(bundle, metric, explicit_version=version)
        sql, _ = render_canonical(
            metric,
            policy_version=version,
            project_id="demo-proj",
            dataset="fitops_secure",
            start=date(2026, 11, 1),
            end=date(2026, 12, 1),
        )
        result = validate_sql(
            sql,
            contract,
            allowed_datasets={"fitops_secure"},
            allowed_project="demo-proj",
        )
        assert result.ok is True, (metric, result.reasons)


def test_tenant_restricted_ids_fail_closed_in_validator(order_contract: BusinessContract) -> None:
    sql = """
    SELECT COUNT(DISTINCT order_id)
    FROM sales.orders
    WHERE status = 'completed'
      AND order_date >= @start_date
      AND order_date < @end_date
    """
    result = validate_sql(
        sql,
        order_contract,
        allowed_datasets={"sales"},
        allowed_tenant_ids=["tenant_a"],
    )
    assert result.ok is False
    assert any("tenant-restricted" in r for r in result.reasons)


def test_access_guard_fails_closed_for_tenant_scope() -> None:
    from contextguard.access_guard import access_allowed, check_access
    from contextguard.models import CallerScope, ResolvedIntent

    checks = check_access(
        CallerScope(principal="x", allowed_tenant_ids=["tenant_1"]),
        ResolvedIntent(metric_id="studio_activation", window_start=date(2026, 11, 1)),
    )
    assert access_allowed(checks) is False
    assert any(c.name == "tenant_scope" and not c.passed for c in checks)
