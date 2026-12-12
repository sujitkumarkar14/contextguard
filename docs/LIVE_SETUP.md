# Live FitOps setup (dedicated test project)

Offline `audit-sql` and contract validation need **no** GCP credentials. This guide is only for the FitOps reference application (`ask`, live Knowledge Catalog, BigQuery).

**Use a dedicated personal test project.** Scripts that replace tables, change dataset ACLs, or remove IAM bindings require explicit acknowledgment flags and will refuse to run otherwise.

## Prerequisites

- Python 3.12+, `gcloud`, `bq`, Node 22.12+ (only if publishing OKF Context Sets with `kcmd`)
- Separate **setup** identity (admin) vs **runtime** service account (no Owner/Editor on runtime)
- User ADC able to impersonate the runtime SA

### Required APIs (test project)

Enable at least:

| API | Why |
|-----|-----|
| BigQuery API | Jobs, datasets, authorized views |
| Dataplex API / Knowledge Catalog | LookupContext on Context Set entries |
| Vertex AI API | Gemini SQL proposals |
| IAM Service Account Credentials API | Token minting for impersonation |

### Least-privilege IAM

**Caller / setup user (ADC):**

| Permission / role | Purpose |
|-------------------|---------|
| `roles/iam.serviceAccountTokenCreator` on the runtime SA | Impersonate runtime identity |
| Admin-equivalent only while provisioning | Create datasets/views/Context Sets (narrow afterward) |

**Runtime SA (`CONTEXTGUARD_RUNTIME_SA`) — least privilege:**

| Permission | Scope | Purpose |
|------------|-------|---------|
| `roles/bigquery.jobUser` | Project | Run query jobs |
| Dataset **READER** (or equivalent table read) | **`fitops_secure` only** | Read authorized views |
| Vertex AI user / prediction access for Gemini | Project (as used by Vertex) | Model inference under impersonation |
| Knowledge Catalog / Dataplex read for LookupContext | Context Set entries in `us` | Retrieve grounding text |

**Do not** grant the runtime SA:

- Project-wide `roles/bigquery.dataViewer`
- Reader on raw **`fitops`** (or `FITOPS_RAW_DATASET`)
- Owner / Editor

Impersonation flow: user ADC → mint runtime credentials → BigQuery / Vertex / LookupContext as the runtime SA. ContextGuard does **not** fall back to admin ADC for runtime queries.

### Expected Context Set (implementation)

The live pipeline looks up entries under:

- **Location:** `us` (`KC_LOCATION`, default)
- **Entry group / Context Set id:** `fitops-business-context` (`FITOPS_CONTEXT_SET`)
- **Entry paths used by code** (see `POLICY_ENTRY_PATHS` in `src/contextguard/pipeline.py`):
  - `…/entries/documents/policies/activation_policy_v{1,2}`
  - `…/entries/documents/concepts/net_revenue`
  - `…/entries/documents/concepts/app_publication`
  - `…/entries/agents`

Publish the FitOps OKF bundle (`knowledge/fitops/bundle/`) so those entry paths exist.

## Runtime SA and impersonation

1. Create `CONTEXTGUARD_RUNTIME_SA` in the test project.
2. Grant the roles in the table above (job user + `fitops_secure` reader + Vertex/KC as required).
3. Grant your user `serviceAccountTokenCreator` on that SA.
4. Confirm raw `fitops` reads as the runtime SA fail (expected 403 after hardening).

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
npx --yes skills add AbiramiSukumaran/gcp-agentic-data-skills@7d157eba5625dc1c51bf7f89fb8f319d1904ca83 \
  --skill gcp-knowledge-grounding
```

Then follow that skill’s OKF / `kcmd` publication flow for the FitOps bundle under `knowledge/fitops/bundle/`, targeting Context Set / entry group **`fitops-business-context`** in location **`us`**. ContextGuard does not reimplement Context Set publishing.

## Environment

```bash
cp .env.example .env
# Set GOOGLE_CLOUD_PROJECT, CONTEXTGUARD_RUNTIME_SA
# FITOPS_DATASET=fitops_secure
# FITOPS_RAW_DATASET=fitops
# FITOPS_CONTEXT_SET=fitops-business-context
# KC_LOCATION=us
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
