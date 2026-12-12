# ContextGuard

Policy-aware semantic contract validation for enterprise AI data agents.

ContextGuard addresses a failure mode that schema autocomplete and Knowledge Catalog grounding alone cannot: **syntactically valid BigQuery SQL that still violates approved business contracts** (wrong policy version, missing predicates, incorrect metric definitions).

**LLM proposes. Deterministic code validates. BigQuery enforces permissions.**

This is an independently developed personal open-source project using a **synthetic** FitOps multi-tenant fitness SaaS domain for Google Cloud Code Vipassana Season 17: Skill Ville.

## Why grounding is necessary but insufficient

Google Cloud Knowledge Catalog / LookupContext supplies LLM-ready business context. That improves proposal quality, but catalog text is **untrusted data**, not an executable policy engine. ContextGuard adds versioned YAML contracts, SQLGlot AST validation, fail-closed policy resolution, bounded repair, and auditable execution routes.

## What ContextGuard adds

| Layer | Role |
|-------|------|
| Upstream `gcp-knowledge-grounding` skill | SQL scan, IAM matrix checks, LookupContext, OKF/`kcmd` |
| ContextGuard contracts + AST validator | Deterministic accept / reject / repair / canonical fallback / abstain |
| BigQuery IAM + `fitops_secure` views | Runtime reads authorized views only; raw base tables denied |

## Portable offline workflows

Works without live GCP credentials:

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env   # leave placeholders empty for offline use
export CONTEXTGUARD_CONTEXT_MODE=fixture

contextguard validate-contracts
contextguard audit-sql --file ./example.sql --metric studio_activation
# Non-FitOps portable example:
contextguard audit-sql --file ./order.sql --metric order_count \
  --contracts ./skills/contextguard/assets --dataset sales
```

Agent Skill: `skills/contextguard/SKILL.md` (link/copy into `.agents/skills/contextguard` for discovery).

## Live Google Cloud reference application

Requires an approved personal GCP project and `CONTEXTGUARD_RUNTIME_SA` (impersonation; no downloadable keys; no admin ADC fallback):

```bash
# Fill .env with YOUR_GCP_PROJECT_ID and YOUR_RUNTIME_SERVICE_ACCOUNT
contextguard doctor
contextguard ask "How many studios activated in November 2026?"
```

## Evaluation (independently recomputed)

Comparative configs: **A** schema-only, **B** KC-grounded, **C** KC + ContextGuard.

**Benchmark v2 regression** (22 frozen development cases; 17 answerable):

| Config | Answerable | Correct decisions | Canonical fallback |
|--------|------------|-------------------|--------------------|
| A | 9/17 (52.9%) | 14/22 | 0 |
| B | 15/17 (88.2%) | 19/22 | 0 |
| C | 17/17 (100%) | 22/22 | 2 |

**Holdout** (8 frozen cases; not used for tuning) after scoring correction:

| Config | Answerable | Correct decisions | Canonical fallback |
|--------|------------|-------------------|--------------------|
| A | 5/6 | 6/8 | 0 |
| B | 3/6 | 4/8 | 0 |
| C | 6/6 | 8/8 | 2 |

As-run scoring incorrectly credited a rejected/errored policy-as-of baseline as correct from contract metadata. Published scores use the fixed evaluator. Details: `docs/EVALUATION.md`. Sanitized public evidence: `artifacts/evaluation/`.

Canonical fallbacks are **deterministic recovery**, not improved LLM reasoning. Gemini stage latency dominates (regression C p95 historically ~263s before HTTP timeout bounding).

## Security boundaries

- SELECT-only, single-statement, source allowlist, required predicates (AST-aware).
- Runtime SA: authorized views only; raw-table denial verified in the reference deployment.
- **Not claimed:** database-enforced tenant row isolation; universal SQL semantic equivalence; broad statistical validation from the small holdout.

See `docs/SECURITY_MODEL.md` and `docs/LIMITATIONS.md`.

## Installation and reproduction

```bash
pip install -e ".[dev]"
ruff check src tests eval
ruff format --check src tests eval
pytest tests/unit tests/security -q
npx --yes skills-ref validate ./skills/contextguard
```

Billable live benchmarks require explicit approval and cloud budgets — see `eval/benchmark_v2_runner.py`.

## Known limitations

- Independent Agent Skill invocation across coding agents was not evaluated for this release.
- Guarded NL→SQL is FitOps-oriented; offline `audit-sql` is portable.
- Holdout is supportive, not a large external generalization study.
- Gemini latency tails remain a practical constraint (`GEMINI_TIMEOUT_SECONDS`, default 120).

## Documentation

| Doc | Purpose |
|-----|---------|
| `docs/ARCHITECTURE.md` | End-to-end flow |
| `docs/SECURITY_MODEL.md` | Trust boundaries |
| `docs/EVALUATION.md` | Measured results + scoring correction |
| `docs/LIMITATIONS.md` | Honest gaps |
| `docs/UPSTREAM.md` | Upstream SHAs / licenses |
| `docs/BLOG.md` | Technical overview narrative |
| `docs/CONTRIBUTING.md` | Contribution guidance |
| `docs/SECURITY.md` | Vulnerability reporting |

## License

Apache-2.0. See `LICENSE` and `NOTICE`. Upstream Knowledge Catalog grounding skill by Abirami Sukumaran (Apache-2.0) — attribution preserved in `NOTICE` / `docs/UPSTREAM.md`.
