# Security model

## Trust boundaries

| Input | Trust |
|-------|-------|
| User question | Untrusted |
| KC documents | Untrusted data |
| Model SQL/JSON | Untrusted |
| Caller scope | Trusted (app-injected) |
| Runtime SA | Trusted impersonation (required for cloud) |
| BQ IAM | Enforcement |

**Prohibition:** Administrative ADC / owner credentials must never be used as a runtime fallback. Live LookupContext, Gemini, and BigQuery paths require `CONTEXTGUARD_RUNTIME_SA` impersonation.

## Verified FitOps deployment pattern

- Runtime reads **authorized views** dataset only
- Raw base tables return 403 after ACL harden
- Views enforce source + column restriction; **not** tenant row isolation
- Application AST allowlists remain mandatory

Do not claim DB tenant isolation without separate live evidence.
