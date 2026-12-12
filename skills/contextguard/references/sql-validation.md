# SQL validation

`contextguard.sql_validator.validate_sql` — SQLGlot, BigQuery dialect.

**Mandatory before claiming contract compliance.** If the package cannot import or `audit-sql` cannot run → report **BLOCKED** / **NOT_RUN**. Do not substitute LLM manual review.

Offline `audit-sql` sets `execution_status=audit_only`: that is **contract compliance**, not verified cloud execution.

## Checks (implemented in code)

- Exactly one statement; SELECT/WITH only
- Reject INSERT/UPDATE/DELETE/DROP/CREATE/ALTER/…
- Approved source tables / dataset allowlist
- Production `account_type` predicate when contract excludes demo/test
- Payment predicates for activation v2 on the **active** query path (unused CTEs do not satisfy)
- Reject `OR TRUE` / `1=1` style bypasses near payment rules
- Aggregation shape (COUNT vs SUM)
- Reporting window markers (`@start_date` / `@end_date` or bounds)
- Optional tenant literal allowlist

## Repair / canonical (pipeline)

- At most one model repair after validation failure
- Authorization denial → **no repair**
- Canonical fallback SQL is validated and dry-run/executed through the same gates

## Limits

Not universal semantic equivalence. Unsupported shapes → reject / abstain.

## Offline audit

```bash
contextguard audit-sql --file q.sql --metric net_revenue --contracts ./contracts --dataset fitops_secure
# or: python "$SKILL_ROOT/scripts/audit_sql.py" --file q.sql --metric net_revenue --contracts ./contracts --dataset fitops_secure
```
