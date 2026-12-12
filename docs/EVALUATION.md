# ContextGuard Evaluation

## Benchmark v1 (immutable archive)

**Label:** development / regression benchmark (22 goldens used during engine development; not an unseen holdout set).  
**Archive:** `artifacts/evaluation/v1-archive/` (SHA-256 checksums verified PASS).  
**Freeze / run commits (historical development provenance; not necessarily reachable from this public repository):** freeze `d1c7c15`; reported `f418ab0`.

### Measured answerable accuracy (17 answerable cases)

| Config | Answerable accuracy | Correct decisions (22) | Canonical fallback | Repairs | Gemini | BQ |
|--------|---------------------|------------------------|--------------------|---------|--------|-----|
| A schema-only | 9/17 = **52.9%** | 13/22 | 0 | 0 | — | — |
| B KC-grounded | 13/17 = **76.5%** | 17/22 | 0 | 0 | — | — |
| C KC + ContextGuard | 14/17 = **82.4%** | 18/22 | 3 | 0 | **44**/110 | **80**/200 |

### Known v1 C answerable misses

| Case | Classification |
|------|----------------|
| `act_boundary_jul_2026_v2_start` | False refusal (intent date parse) |
| `rev_excludes_demo_test` | False refusal / ambiguous month without year |
| `act_oct_2026_v2` | **Infrastructure** KC HTTP 429 (not semantic abstain) |

Gemini accounting: 44 = 66 config-case rows − 22 early intent/forced-abstain paths (no model call); 0 repairs.

---

## Benchmark v2

**Artifacts:** `artifacts/evaluation/v2/` (does **not** overwrite v1-archive).  
**Protocol:** `eval/benchmark_v2_protocol.json` · runner `eval/benchmark_v2_runner.py`.  
**Independent recompute:** `artifacts/evaluation/v2/independent_recompute.json`.

### Fairness

- Single live LookupContext snapshot frozen for **B and C** (`context_snapshot.txt`, digest `2b1e0a7f4d29fddc…`).
- Config **A** receives schema only (`mode=schema_only`; no policy digest in provenance).
- C uses injected frozen snapshot (no per-case KC refetch); markers include `cache=frozen_benchmark_snapshot`.

### Regression goldens (22 cases) — recomputed

| Config | Answerable | Behavioral | Correct decisions | Initial accepted | Repairs | Canonical fallback | False refusals | Infra | Median latency | p95 latency |
|--------|------------|------------|-------------------|------------------|---------|--------------------|----------------|-------|----------------|-------------|
| A | 9/17 = **52.9%** | 5/5 | 14/22 | 14 | 0 | 0 | 4 | 0 | 16.0s | 248.6s |
| B | 15/17 = **88.2%** | 4/5 | 19/22 | 15 | 0 | 0 | 2 | 0 | 18.2s | 259.0s |
| C | 17/17 = **100%** | 5/5 | 22/22 | 16 | 0 | **2** | 0 | 0 | 16.4s | 263.1s |

Canonical fallback successes are **deterministic recovery**, not improved LLM reasoning. Regression C fallbacks: 2 (including `app_approved_unpublished_not_counted` scored via canonical path).

### v1 → v2 Config C answerable improvements

| Case | v1 | v2 |
|------|----|----|
| `act_boundary_jul_2026_v2_start` | false refusal | correct (initial) |
| `rev_excludes_demo_test` | false refusal | correct (initial) |
| `act_oct_2026_v2` | KC 429 infra | correct (initial; shared snapshot) |
| `app_approved_unpublished_not_counted` | wrong | correct **via canonical fallback** |

No Config C regressions vs v1 on this set.

### Holdout (8 frozen cases; not used for tuning)

**Scoring note:** as-run scoring credited `holdout_policy_asof_jul` on configs A/B as correct when `execution_status` was `rejected_safety` / `execution_error` with `answer=None`, because the evaluator treated contract/intent `policy_version` metadata as the returned answer. Raw as-run evidence is preserved privately. Published scores below are recomputed with the fixed evaluator (answer must return policy version 2 with `execution_status=ok`).

| Config | Answerable | Behavioral | Correct decisions | Canonical fallback | Median | p95 |
|--------|------------|------------|-------------------|--------------------|--------|-----|
| A | 5/6 = 83.3% | **1/2** | **6/8** | 0 | 16.7s | 28.1s |
| B | 3/6 = 50.0% | **1/2** | **4/8** | 0 | 19.7s | 242.1s |
| C | 6/6 = **100%** | 2/2 | **8/8** | **2** | 20.6s | 50.4s |

Holdout A/B miss on `holdout_policy_asof_jul` after correction: baselines proposed SQL (or empty/unsafe SQL) instead of returning the resolved policy definition; only Config C’s definition short-circuit returned version 2. Holdout B answerable misses remain primarily empty/unsafe SQL rejects (false refusals). Holdout C canonical fallbacks: 2 (deterministic).

### Cloud operations (measured run ceilings)

| Meter | Used | Ceiling |
|-------|------|---------|
| Gemini | **74** | 120 |
| BigQuery jobs | **126** | 220 |
| Max bytes / query | 100,000,000 | 100,000,000 |

### Stage latency (Config C regression, where recorded)

| Stage | Median | p95 |
|-------|--------|-----|
| intent | ~0.07ms | ~0.1ms |
| context_retrieval (frozen) | ~0.05ms | ~0.1ms |
| model_inference | ~15.3s | ~262s |
| sql_validation | ~4.5ms | ~10ms |
| dry_run | ~0.73s | ~1.3s |
| query_execution | ~1.7s | ~2.0s |

Latency outliers remain dominated by Gemini tail latency (p95), not validation.

### Scoring integrity notes

- `holdout_policy_asof_jul` evaluator defect corrected (see Holdout section).
- Config C `scope_missing_context_abstain` previously used a fabricated abstain record in historical as-run rows. Runners now exercise the real empty-context fail-closed path; historical as-run rows retain the forced marker.
- Model/transport `model_error` and auth/quota BigQuery failures no longer fall through to canonical success.

### Adversarial

`artifacts/evaluation/v2/adversarial-results.json` — `tests/security` **17 passed** (deterministic local corpus).

### Conclusions

1. Reliability fixes resolved v1’s two intent false refusals and the KC 429 infra miss on the shared-snapshot path.
2. ContextGuard (C) remains strongest on answerable accuracy; B improved vs v1 on regression but was weaker on holdout empty-SQL cases.
3. Canonical fallback remains an explicit reliability path and must not be credited as LLM improvement.
4. Holdout supports generalization claims for C on this frozen 8-case set; still not a large external benchmark.
