# ContextGuard

Policy-aware semantic contract validation for enterprise AI data agents.

**LLM proposes. Deterministic code validates. BigQuery enforces permissions.**

ContextGuard addresses a failure mode that schema autocomplete and Knowledge Catalog grounding alone cannot: **syntactically valid BigQuery SQL that still violates approved business contracts** (wrong policy version, missing predicates, incorrect metric definitions).

This is an independently developed personal open-source project using a **synthetic** FitOps multi-tenant fitness SaaS domain for Google Cloud Code Vipassana Season 17: Skill Ville.

## Architecture

```mermaid
flowchart LR
  Q[NL question] --> S[Trusted caller scope]
  S --> I[Intent resolver]
  I --> KC[Knowledge Catalog / fixture]
  I --> SCH[Observed schema]
  KC --> P[Policy + YAML contracts]
  SCH --> G[Gemini SQL proposal]
  P --> G
  G --> V[SQLGlot AST + contract gates]
  V -->|invalid| R[One repair]
  R --> V
  V -->|still invalid| C[Canonical SQL or abstain]
  V -->|valid| D[BigQuery dry-run / execute]
  C --> D
```

## Upstream grounding vs ContextGuard

| Layer | Role |
|-------|------|
| Upstream [`gcp-knowledge-grounding`](https://github.com/AbiramiSukumaran/gcp-agentic-data-skills) | SQL scan, IAM matrix checks, LookupContext, OKF/`kcmd` |
| **ContextGuard** | Versioned YAML contracts, SQLGlot AST validation, fail-closed policy resolution, bounded repair, auditable execution |
| BigQuery IAM + `fitops_secure` views | Runtime reads authorized views only; raw base tables denied |

Agent Skill: [`skills/contextguard/SKILL.md`](skills/contextguard/SKILL.md)  
Installation detail: [`skills/contextguard/references/installation.md`](skills/contextguard/references/installation.md)  
Live FitOps setup: [`docs/LIVE_SETUP.md`](docs/LIVE_SETUP.md)  
Evaluation: [`docs/EVALUATION.md`](docs/EVALUATION.md) · Limitations: [`docs/LIMITATIONS.md`](docs/LIMITATIONS.md) · Blog: [`docs/BLOG.md`](docs/BLOG.md)

## Offline quickstart (no GCP credentials)

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env   # leave placeholders empty for offline use

contextguard validate-contracts

# Portable non-FitOps examples (committed under examples/)
contextguard audit-sql \
  --file examples/nonfitops/order_count_valid.sql \
  --metric order_count \
  --contracts examples/nonfitops \
  --dataset sales
# → accepted

contextguard audit-sql \
  --file examples/nonfitops/order_count_missing_condition.sql \
  --metric order_count \
  --contracts examples/nonfitops \
  --dataset sales
# → rejected (missing status = 'completed')

contextguard audit-sql \
  --file examples/nonfitops/order_count_wrong_aggregation.sql \
  --metric order_count \
  --contracts examples/nonfitops \
  --dataset sales
# → rejected (COUNT without DISTINCT)

# FitOps-shaped offline audits (local contracts; still no cloud)
contextguard audit-sql \
  --file examples/fitops/studio_activation_valid.sql \
  --metric studio_activation \
  --policy-version 2 \
  --dataset fitops_secure
# → accepted

contextguard audit-sql \
  --file examples/fitops/studio_activation_invalid.sql \
  --metric studio_activation \
  --policy-version 2 \
  --dataset fitops_secure
# → rejected (production / payment / window failures)
```

Link or copy `skills/contextguard` into your agent skills path for discovery. Offline helpers:

```bash
python skills/contextguard/scripts/audit_sql.py \
  --file examples/nonfitops/order_count_valid.sql \
  --metric order_count \
  --contracts examples/nonfitops \
  --dataset sales
```

## Live reference application

Requires a dedicated test project and `CONTEXTGUARD_RUNTIME_SA` (impersonation; no downloadable keys; no admin ADC fallback). See [`docs/LIVE_SETUP.md`](docs/LIVE_SETUP.md).

```bash
export CONTEXTGUARD_CONTEXT_MODE=live
contextguard doctor
contextguard ask "How many studios activated in November 2026?"
```

**Note:** `CONTEXTGUARD_CONTEXT_MODE=fixture` only substitutes local markdown for Knowledge Catalog grounding. Metric `ask` still calls Gemini and BigQuery. Use `audit-sql` for fully offline validation.

## Evaluation (historical live + independently recomputed)

Comparative configs: **A** schema-only, **B** KC-grounded, **C** KC + ContextGuard.

| Suite | A | B | C | Notes |
|-------|---|---|---|-------|
| v2 regression (22 / 17 answerable) | 9/17 · 14/22 | 15/17 · 19/22 | 17/17 · 22/22 | Historical live run; C includes 2 canonical fallbacks |
| Holdout (8; corrected) | **6/8** | **4/8** | **8/8** | Independently recomputed; C includes 2 canonical fallbacks |

These scores are **not** a fresh live certification of every later engine or validator patch (including v0.1.1 strengthening). See [`docs/EVALUATION.md`](docs/EVALUATION.md).

## Validation grammar (v0.1.1)

| Category | What it means |
|----------|----------------|
| **Enforced (AST)** | Single SELECT/WITH; table/dataset/project allowlists; approved joins; simple `column = 'literal'` required predicates in effective WHERE; `COUNT(DISTINCT …)` / signed `SUM`; reporting-field window bounds; payment/production gates; reject set-ops/DML/DDL |
| **Unenforced prose** | Narrative YAML conditions (milestones, derived activation formulas, free-text notes) are not fully AST-checked |
| **Unsupported SQL** | Rejected (not silently accepted) |
| **Historical live eval** | Archived Benchmark v2 / corrected holdout — not a live re-cert of every later patch |
| **Offline v0.1.1 verify** | Unit/security tests + `examples/` audits exercise the strengthened validator without cloud |

Also: no DB tenant row isolation (tenant-restricted scopes **fail closed**); canonical fallback is deterministic recovery; timeouts bound HTTP / `job.result()` only. Details: [`skills/contextguard/references/sql-validation.md`](skills/contextguard/references/sql-validation.md), [`docs/LIMITATIONS.md`](docs/LIMITATIONS.md).

## Documentation

| Doc | Purpose |
|-----|---------|
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | End-to-end flow |
| [`docs/SECURITY_MODEL.md`](docs/SECURITY_MODEL.md) | Trust boundaries |
| [`docs/LIVE_SETUP.md`](docs/LIVE_SETUP.md) | Live provisioning |
| [`docs/EVALUATION.md`](docs/EVALUATION.md) | Measured results + scoring correction |
| [`docs/LIMITATIONS.md`](docs/LIMITATIONS.md) | Honest gaps |
| [`docs/UPSTREAM.md`](docs/UPSTREAM.md) | Upstream SHAs / licenses |
| [`docs/BLOG.md`](docs/BLOG.md) | Technical narrative |
| [`docs/CONTRIBUTING.md`](docs/CONTRIBUTING.md) | Contribution guidance |
| [`docs/SECURITY.md`](docs/SECURITY.md) | Vulnerability reporting |

## License

Apache-2.0. See `LICENSE` and `NOTICE`. Upstream Knowledge Catalog grounding skill by Abirami Sukumaran (Apache-2.0) — attribution preserved in `NOTICE` / `docs/UPSTREAM.md`.
