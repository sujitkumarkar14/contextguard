# ContextGuard: when Knowledge Catalog grounding is not enough

## The problem

Enterprise NL→SQL agents fail in ways schema autocomplete cannot see: wrong metric definitions, stale policy versions, missing predicates, and “valid” SQL that violates business contracts. Google Cloud Knowledge Catalog grounding helps — but grounding alone is not validation.

## What we measured (historical live Benchmark v2)

On Benchmark v2’s frozen 17 answerable regression cases (synthetic FitOps domain), measured in a historical live run:

| Configuration | Answerable accuracy | Correct decisions (22) |
|---------------|---------------------|------------------------|
| A — schema-only | 52.9% (9/17) | 14/22 |
| B — KC-grounded | 88.2% (15/17) | 19/22 |
| C — KC + ContextGuard | 100% (17/17) | 22/22 |

Config C’s two answerable wins via **canonical fallback** are deterministic recovery, not improved LLM reasoning. An 8-case frozen holdout (not used for tuning) also favors C (**8/8** correct decisions after a scoring correction that stopped crediting rejected baselines for policy-as-of answers). This is supportive evidence, not a large external statistical study.

**Important:** those historical live results **predate subsequent release fixes**, including later fail-closed engine remediations and the v0.1.1 AST contract-validation strengthening. Do **not** treat published tables as a fresh live certification of the current validator without a new approved live benchmark.

## Architecture in one sentence

**LLM proposes. Deterministic validators decide. BigQuery enforces IAM.**

Versioned YAML contracts, SQLGlot (BigQuery dialect), fail-closed policy resolution, ≤1 repair, runtime SA impersonation only (no admin ADC fallback), authorized `fitops_secure` views (raw tables denied).

## Agent Skill packaging

ContextGuard ships as a portable Agent Skill (`skills/contextguard`): offline contract validation and SQL audit work without FitOps cloud. Guarded NL→SQL remains FitOps-oriented for this release. Upstream `gcp-knowledge-grounding` handles scan/IAM/LookupContext/OKF — ContextGuard does not reimplement those helpers.

## Honest limits

- Regression goldens were used during engine development; holdout is small.
- Authorized views are source/column isolation — not tenant row isolation; tenant-restricted scopes fail closed.
- Gemini latency tails can dominate end-to-end time; validation stages are milliseconds.
- Bounded grammar: unsupported SQL shapes are rejected rather than silently accepted.
- Independent coding-agent Skill invocation was not fully evaluated as an automated suite for 0.1.0.

## Takeaway

Grounding and validation are complementary. Catalog text stays untrusted data; executable decisions stay in code.
