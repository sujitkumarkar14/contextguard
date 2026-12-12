# Known Limitations

Honest technical constraints of this release. Update when blockers or design constraints change.

## Runtime and platform

1. **Gemini model:** `gemini-2.5-flash` returned 404 in this project; verified working model is **`gemini-3-flash-preview`** with Vertex location **`global`**.
2. **Table-only LookupContext** returns schemas; **policy prose** is retrieved by calling LookupContext on Context Set **entry paths** (or SearchEntries then entry LookupContext). The ContextGuard adapter must include entry discovery for full policy text.
3. **Runtime SA** reads **`fitops_secure` authorized views** only; raw `fitops` tables return 403 (verified in the reference deployment). **Tenant-specific** row isolation remains **application-level** (not database-enforced). Tenant-restricted caller scopes **fail closed** (no silent unrestricted execution).
4. Gemini HTTP calls are bounded by `GEMINI_TIMEOUT_SECONDS` (default 120s). BigQuery `QUERY_TIMEOUT_SECONDS` bounds **`job.result()` wait only**, not a full end-to-end wall-clock deadline. Model latency remains the dominant stage; validation stages are milliseconds. Historical benchmark p95 tails near ~4 minutes were observed before the HTTP bound.

## Validator and contract enforcement

- Limited SQL grammar / contract patterns; **not** universal SQL semantic equivalence. Unsupported shapes (e.g. set operations, DDL/DML) are rejected.
- Machine-checkable `required_conditions` are simple `column = 'literal'` predicates enforced in effective WHERE clauses. Prose conditions (milestones, derived activation dates, etc.) are **not** fully AST-enforced; specialized gates (production filter, payment predicates) cover FitOps activation.
- At most one model repair attempt, then canonical template or abstain.
- Offline SQL audit + contracts are portable; guarded NL→SQL remains FitOps-oriented.
- `CONTEXTGUARD_CONTEXT_MODE=fixture` is **not** fully offline `ask`: it only substitutes local markdown for Knowledge Catalog grounding; metric `ask` still uses Gemini and BigQuery.
- An audit `ok` means the SQL passed the **bounded** contract checks that are implemented — not comprehensive proof of all business prose in the YAML.

## Evaluation and packaging

- Synthetic FitOps volume is 6,738 rows (seed 20261211).
- Regression goldens (22 cases) are a **development/regression** set, not an unseen holdout.
- Holdout is 8 frozen cases — supportive evidence, not a large external generalization study.
- Config B holdout answerable accuracy was weak (empty/unsafe SQL rejects); do not over-claim KC-only robustness.
- Production-only and tenant filters are **not** embedded in shared views (semantic traps retained for evaluation).
- Fresh live Benchmark v2 was not re-executed on every later engine or validator remediation commit (including v0.1.1). Published v2 scores are as-run / independently recomputed evidence for the frozen protocol, not a live re-certification of every subsequent patch.
- Historical development commit SHAs cited in evaluation manifests may be inaccessible from this public repository; treat them as provenance labels for the archived evidence, not as links into private history.
