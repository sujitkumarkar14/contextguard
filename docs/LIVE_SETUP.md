# Live FitOps setup (dedicated test project)

Offline `audit-sql` and contract validation need **no** GCP credentials. This guide is only for the FitOps reference application (`ask`, live Knowledge Catalog, BigQuery).

**Use a dedicated personal test project.** Scripts that replace tables, change dataset ACLs, or remove IAM bindings require explicit acknowledgment flags and will refuse to run otherwise.

## Prerequisites

- Python 3.12+, `gcloud`, `bq`, Node 22.12+ (only if publishing OKF Context Sets with `kcmd`)
- APIs (enable in the test project as needed): BigQuery, Dataplex / Knowledge Catalog, Vertex AI (Gemini)
- Separate setup identity (admin) vs runtime service account (no Owner/Editor on runtime)
- Ability to impersonate the runtime SA from your user ADC (`roles/iam.serviceAccountTokenCreator`)

## Runtime SA and impersonation

1. Create `CONTEXTGUARD_RUNTIME_SA` in the test project.
2. Grant the SA BigQuery job user at project scope and **READER** on `fitops_secure` only (after views exist).
3. Do **not** grant runtime access to raw `fitops` tables.
4. Configure user ADC so it can impersonate the runtime SA. ContextGuard does **not** fall back to admin ADC for runtime queries.

## Synthetic data

```bash
python data/generate_synthetic_data.py
```

## Load raw BigQuery tables

Loads into **`FITOPS_RAW_DATASET`** (default `fitops`), never into the authorized-view dataset.

```bash
export PROJECT_ID=YOUR_TEST_PROJECT
export GOOGLE_CLOUD_PROJECT="$PROJECT_ID"
export FITOPS_RAW_DATASET=fitops
export FITOPS_DATASET=fitops_secure
export CONTEXTGUARD_ALLOW_BQ_LOAD=1
export CONTEXTGUARD_CONFIRM_PROJECT="$PROJECT_ID"
bash infra/load_fitops_bq.sh
```

## Authorized views

```bash
export CONTEXTGUARD_ALLOW_SECURE_SETUP=1
export CONTEXTGUARD_CONFIRM_PROJECT="$PROJECT_ID"
bash infra/setup_fitops_secure.sh
```

This creates `fitops_secure` views over raw `fitops` tables and hardens ACLs so the runtime SA cannot read raw base tables.

## Knowledge Catalog Context Set (upstream skill)

Install the upstream grounding skill (pinned in `skills-lock.json` / `docs/UPSTREAM.md`):

```bash
npx --yes skills add AbiramiSukumaran/gcp-agentic-data-skills/skills/gcp-knowledge-grounding \
  --commit 7d157eba5625dc1c51bf7f89fb8f319d1904ca83
```

Then follow that skill’s OKF / `kcmd` publication flow for the FitOps bundle under `knowledge/fitops/bundle/`. ContextGuard does not reimplement Context Set publishing.

## Environment

```bash
cp .env.example .env
# Set GOOGLE_CLOUD_PROJECT, CONTEXTGUARD_RUNTIME_SA
# FITOPS_DATASET=fitops_secure
# FITOPS_RAW_DATASET=fitops
export CONTEXTGUARD_CONTEXT_MODE=live
```

## Modes

| Mode | Meaning |
|------|---------|
| Offline `audit-sql` / `validate-contracts` | No GCP |
| `CONTEXTGUARD_CONTEXT_MODE=fixture` | Local markdown grounding for `ask`; **still calls Gemini + BigQuery** for metric SQL |
| `CONTEXTGUARD_CONTEXT_MODE=live` | Live LookupContext + Gemini + BigQuery |

## Doctor and demo

```bash
contextguard doctor
contextguard ask "How many studios activated in November 2026?"
```

## Timeouts (honest bounds)

- `QUERY_TIMEOUT_SECONDS` — BigQuery `job.result()` wait only (not a full end-to-end wall clock).
- `GEMINI_TIMEOUT_SECONDS` — HTTP timeout for model calls.

## Cleanup and cost

- Delete datasets / Context Sets when finished.
- Keep `BQ_MAXIMUM_BYTES_BILLED` low.
- Live benchmarks require `--execute --approve-token BUDGET_APPROVED` and explicit budgets.
