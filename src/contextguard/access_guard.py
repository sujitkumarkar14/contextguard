"""Application-level access gate (separate from BigQuery IAM)."""

from __future__ import annotations

from contextguard.models import CallerScope, ResolvedIntent, ValidationCheck


def check_access(scope: CallerScope, intent: ResolvedIntent) -> list[ValidationCheck]:
    checks: list[ValidationCheck] = []
    # Tenant-restricted execution (row filter rewriting) is not implemented.
    # Fail closed rather than running unrestricted SQL under a restricted scope.
    if scope.allowed_tenant_ids is not None:
        checks.append(
            ValidationCheck(
                name="tenant_scope",
                passed=False,
                detail=(
                    "tenant-restricted requests are fail-closed: "
                    "ContextGuard does not rewrite or enforce per-tenant row filters"
                ),
            )
        )
    else:
        checks.append(
            ValidationCheck(
                name="tenant_scope",
                passed=True,
                detail="unrestricted tenant scope (application-level; not DB-enforced)",
            )
        )

    if "production" not in scope.allowed_account_types:
        checks.append(
            ValidationCheck(
                name="account_type_scope",
                passed=False,
                detail="caller scope excludes production analytics",
            )
        )
    else:
        checks.append(ValidationCheck(name="account_type_scope", passed=True))

    allowed = set(scope.allowed_datasets)
    if "fitops_secure" not in allowed and "fitops" not in allowed:
        checks.append(
            ValidationCheck(
                name="dataset_scope",
                passed=False,
                detail="fitops dataset not in caller allowlist",
            )
        )
    else:
        checks.append(ValidationCheck(name="dataset_scope", passed=True))

    metric = intent.metric_id
    if metric == "net_revenue":
        if (
            "finance.read" not in scope.access_scopes
            and "analytics.read" not in scope.access_scopes
        ):
            checks.append(
                ValidationCheck(
                    name="scope_finance",
                    passed=False,
                    detail="net_revenue requires finance.read or analytics.read",
                )
            )
        else:
            checks.append(ValidationCheck(name="scope_ok", passed=True))
    elif metric in {"studio_activation", "app_publication"}:
        if "analytics.read" not in scope.access_scopes:
            checks.append(
                ValidationCheck(
                    name="scope_analytics",
                    passed=False,
                    detail="missing analytics.read scope",
                )
            )
        else:
            checks.append(ValidationCheck(name="scope_ok", passed=True))
    else:
        checks.append(
            ValidationCheck(name="scope_ok", passed=True, detail="no metric-specific scope")
        )

    return checks


def access_allowed(checks: list[ValidationCheck]) -> bool:
    return all(c.passed for c in checks)
