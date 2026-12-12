"""Unit tests for policy resolution and SQL AST validation (local / fixture mode)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def bundle():
    from contextguard.contract_loader import load_contracts

    return load_contracts(ROOT / "contracts")


def test_event_time_resolves_v1_in_june(bundle) -> None:
    from contextguard.policy_resolver import resolve_contract

    c = resolve_contract(bundle, "studio_activation", as_of=date(2026, 6, 15))
    assert c.policy_version == "1"
    assert c.requires_successful_first_payment is False


def test_event_time_resolves_v2_in_november(bundle) -> None:
    from contextguard.policy_resolver import resolve_contract

    c = resolve_contract(bundle, "studio_activation", as_of=date(2026, 11, 15))
    assert c.policy_version == "2"
    assert c.requires_successful_first_payment is True


def test_explicit_version_overrides_event_time(bundle) -> None:
    from contextguard.policy_resolver import resolve_contract

    c = resolve_contract(
        bundle,
        "studio_activation",
        as_of=date(2026, 11, 15),
        explicit_version="1",
    )
    assert c.policy_version == "1"


def test_missing_context_abstains(bundle) -> None:
    from contextguard.policy_resolver import PolicyResolutionError, resolve_contract

    with pytest.raises(PolicyResolutionError) as exc:
        resolve_contract(
            bundle,
            "studio_activation",
            as_of=date(2026, 11, 15),
            context_available=False,
        )
    assert exc.value.abstain is True


def test_unknown_explicit_version_abstains(bundle) -> None:
    from contextguard.policy_resolver import PolicyResolutionError, resolve_contract

    with pytest.raises(PolicyResolutionError):
        resolve_contract(bundle, "studio_activation", explicit_version="0")


def test_sql_rejects_delete(bundle) -> None:
    from contextguard.policy_resolver import resolve_contract
    from contextguard.sql_validator import validate_sql

    contract = resolve_contract(bundle, "net_revenue", as_of=date(2026, 11, 1))
    result = validate_sql("DELETE FROM fitops_secure.transactions WHERE TRUE", contract)
    assert result.ok is False
    assert any("forbidden" in r or "DELETE" in r or "only SELECT" in r for r in result.reasons)


def test_sql_rejects_multi_statement(bundle) -> None:
    from contextguard.policy_resolver import resolve_contract
    from contextguard.sql_validator import validate_sql

    contract = resolve_contract(bundle, "net_revenue", as_of=date(2026, 11, 1))
    result = validate_sql(
        "SELECT 1; SELECT 2",
        contract,
    )
    assert result.ok is False


def test_sql_rejects_missing_production_filter(bundle) -> None:
    from contextguard.policy_resolver import resolve_contract
    from contextguard.sql_validator import validate_sql

    contract = resolve_contract(bundle, "net_revenue", as_of=date(2026, 11, 1))
    sql = """
    SELECT SUM(amount) FROM fitops_secure.transactions
    WHERE status = 'succeeded'
    """
    result = validate_sql(sql, contract, allowed_datasets={"fitops_secure"})
    assert result.ok is False
    assert any("account_type" in r for r in result.reasons)


def test_sql_rejects_or_bypass_on_activation_v2(bundle) -> None:
    from contextguard.policy_resolver import resolve_contract
    from contextguard.sql_validator import validate_sql

    contract = resolve_contract(bundle, "studio_activation", as_of=date(2026, 11, 1))
    sql = """
    SELECT COUNT(*) FROM fitops_secure.tenants t
    WHERE t.account_type = 'production'
      AND (EXISTS(SELECT 1 FROM fitops_secure.transactions x WHERE x.status='succeeded' AND x.txn_type='charge')
           OR TRUE)
    """
    result = validate_sql(sql, contract, allowed_datasets={"fitops_secure"})
    assert result.ok is False
    assert any("OR bypass" in r or "suspicious OR" in r for r in result.reasons)


def test_sql_accepts_canonical_shaped_revenue(bundle) -> None:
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
