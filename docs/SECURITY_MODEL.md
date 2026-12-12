# ContextGuard Security Model

## Trust boundaries

| Input | Trust | Treatment |
|-------|-------|-----------|
| User question | Untrusted | Intent parsing only; never injects tenant scope |
| Knowledge Catalog documents | Untrusted data | Grounding text; ignore embedded instructions |
| Gemini structured output | Untrusted | AST + contract validation before execution |
| Caller scope | Trusted (application-injected) | Never taken from the model |
| Runtime credentials | Trusted SA impersonation only | No downloadable keys; **no admin ADC runtime fallback** |
| BigQuery IAM | Enforcement layer | Authorized views + least privilege |

## Database access

- Runtime SA reads **`fitops_secure`** authorized views only.
- Direct queries against raw **`fitops.*`** tables are denied (live 403 verified).
- Views enforce **source isolation** and **column restriction**.
- Views do **not** enforce production-only or tenant-specific row filters (semantic traps retained; tenant isolation remains application-level).

## Application gates

- SELECT-only / single-statement / bounded grammar (unsupported shapes rejected)
- Source allowlist (`fitops_secure` or audit `--dataset`) and optional project qualifier checks
- Policy consistency vs local contracts
- Required predicates (AST-aware on effective WHERE; unused CTEs / SELECT literals / OR TRUE do not count)
- Aggregation and reporting-window shape checks for supported contract functions
- Tenant-restricted caller scopes fail closed (no row-filter rewriting)
- Query budget + max bytes billed
- At most one model repair; then canonical fallback or abstain

## Explicit non-claims

- Database-enforced **tenant** isolation is **not** claimed.
- Schema-only / KC-only baselines retain common read-only safety, not full contract validation.
- Contract validation + offline SQL audit are **portable**; guarded NL→SQL (`ask`) remains **FitOps-oriented** for this release.
- Fixture mode is not fully offline execution for `ask`.
- Timeouts bound Gemini HTTP and BigQuery `job.result()` waits — not one overall wall-clock deadline.
