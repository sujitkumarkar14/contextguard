# SQL validation

`contextguard.sql_validator.validate_sql` — SQLGlot, BigQuery dialect.

**Mandatory before claiming contract compliance.** If the package cannot import or `audit-sql` cannot run → report **BLOCKED** / **NOT_RUN**. Do not substitute LLM manual review.

Offline `audit-sql` sets `execution_status=audit_only`: that is **bounded contract compliance**, not verified cloud execution and not proof that every YAML prose field was enforced.

## Enforced structural checks (code)

- Exactly one statement; SELECT / WITH only
- Reject INSERT/UPDATE/DELETE/DROP/CREATE/ALTER/TRUNCATE and set ops (UNION/INTERSECT/EXCEPT)
- Approved source tables; dataset allowlist; optional project qualifier (`allowed_project`)
- Approved join pairs when `approved_joins` is declared
- Production `account_type` predicate when contract excludes demo/test (effective WHERE / CTE WHERE; not OR TRUE)
- Simple `required_conditions` of form `column = 'literal'` in effective WHERE (not SELECT literals, unrelated subqueries, or OR TRUE)
- Payment predicates for activation v2 on the **active** query path (unused CTEs do not satisfy); OR TRUE bypass rejected
- Aggregation shapes: `count_distinct` → `COUNT(DISTINCT measure)`; `sum_signed` → signed `SUM(CASE…)` / difference of SUMs; plain `sum` / `count` when declared
- Reporting window bounds on `reporting_window.field` with `@start_date` / `@end_date` (or name markers)
- Tenant-restricted `allowed_tenant_ids`: **fail closed** (no row-filter rewriting)

Initial proposal, repair, and canonical fallback paths pass the **same** `allowed_datasets` + `allowed_project` into `validate_sql`.

## Unenforced prose / YAML fields

Examples that are **not** fully AST-enforced as free-text:

- Milestone lists, derived `activation_date` formulas, narrative reporting-window sentences
- `null_duplicate_handling` notes beyond specialized FitOps gates
- Arbitrary `IN (...)` / complex boolean prose in `required_conditions`

Specialized FitOps gates (production filter, payment tokens) cover common activation cases; they do not make the validator universal.

## Unsupported SQL patterns

Rejected rather than “understood”: multi-statement scripts, DML/DDL, set operations, unapproved tables/datasets/projects, remote/JS functions, and other shapes outside the bounded grammar.

## Historical vs offline (v0.1.1)

- Historical live Benchmark v2 scores are archived evidence; they predate later remediations and this strengthened validator.
- Offline examples + unit/security tests verify the **current** v0.1.1 implementation without claiming fresh live certification.

## Repair / canonical (pipeline)

- At most one model repair after validation failure
- Authorization denial → **no repair**
- Canonical fallback SQL is validated and dry-run/executed through the same gates

## Offline audit

```bash
contextguard audit-sql --file q.sql --metric net_revenue --contracts ./contracts --dataset fitops_secure
# or: python "$SKILL_ROOT/scripts/audit_sql.py" --file q.sql --metric net_revenue --contracts ./contracts --dataset fitops_secure
```
