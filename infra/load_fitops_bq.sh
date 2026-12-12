#!/usr/bin/env bash
# Idempotent FitOps BigQuery RAW table load.
# Loads into FITOPS_RAW_DATASET (default: fitops), NOT the authorized-view dataset.
# Requires explicit PROJECT_ID / GOOGLE_CLOUD_PROJECT and user acknowledgment.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if [[ -f "${ROOT}/.env" ]]; then
  # shellcheck disable=SC1091
  set -a
  source "${ROOT}/.env"
  set +a
fi

PROJECT_ID="${PROJECT_ID:-${GOOGLE_CLOUD_PROJECT:-}}"
if [[ -z "${PROJECT_ID}" ]]; then
  echo "Set PROJECT_ID or GOOGLE_CLOUD_PROJECT to your dedicated test project." >&2
  exit 1
fi
if [[ -z "${CONTEXTGUARD_ALLOW_BQ_LOAD:-}" ]]; then
  echo "Refusing to load: set CONTEXTGUARD_ALLOW_BQ_LOAD=1 after confirming the target project (${PROJECT_ID})." >&2
  exit 2
fi
if [[ "${CONTEXTGUARD_CONFIRM_PROJECT:-}" != "${PROJECT_ID}" ]]; then
  echo "Refusing to load: set CONTEXTGUARD_CONFIRM_PROJECT=${PROJECT_ID} to acknowledge the destination project." >&2
  exit 2
fi

# Raw tables only — authorized views live in FITOPS_DATASET (fitops_secure).
BQ_DATASET="${FITOPS_RAW_DATASET:-fitops}"
BQ_LOCATION="${BQ_LOCATION:-US}"
DATA_DIR="${ROOT}/data/generated"
OUT_DIR="${ROOT}/artifacts/local/bq-load"
mkdir -p "${OUT_DIR}"

if [[ ! -f "${DATA_DIR}/tenants.csv" ]]; then
  echo "Missing ${DATA_DIR}/tenants.csv — run data/generate_synthetic_data.py first." >&2
  exit 1
fi

echo "==> Creating RAW dataset ${PROJECT_ID}:${BQ_DATASET} (${BQ_LOCATION})"
bq --project_id="${PROJECT_ID}" mk \
  --dataset \
  --location="${BQ_LOCATION}" \
  --description="FitOps synthetic multi-tenant fitness SaaS RAW dataset for ContextGuard" \
  "${PROJECT_ID}:${BQ_DATASET}" 2>/dev/null || echo "    dataset exists"

load_table() {
  local table="$1"
  local schema="$2"
  echo "==> Loading ${BQ_DATASET}.${table} (--replace)"
  bq --project_id="${PROJECT_ID}" load \
    --source_format=CSV \
    --skip_leading_rows=1 \
    --replace \
    "${BQ_DATASET}.${table}" \
    "${DATA_DIR}/${table}.csv" \
    "${schema}"
}

load_table tenants \
  "tenant_id:STRING,studio_name:STRING,region:STRING,account_type:STRING,status_cd:STRING,created_at:TIMESTAMP,enabled_at:TIMESTAMP,access_scope:STRING"

load_table onboarding_events \
  "event_id:STRING,tenant_id:STRING,milestone:STRING,event_ts:TIMESTAMP,is_duplicate:STRING"

load_table transactions \
  "txn_id:STRING,tenant_id:STRING,txn_type:STRING,amount:NUMERIC,currency:STRING,status:STRING,txn_ts:TIMESTAMP"

load_table app_releases \
  "release_id:STRING,tenant_id:STRING,app_name:STRING,status:STRING,approved_at:TIMESTAMP,published_at:TIMESTAMP"

load_table support_tickets \
  "ticket_id:STRING,tenant_id:STRING,category:STRING,status:STRING,created_at:TIMESTAMP"

echo "==> Row counts" | tee "${OUT_DIR}/row-counts.txt"
bq --project_id="${PROJECT_ID}" query --use_legacy_sql=false --maximum_bytes_billed="${BQ_MAXIMUM_BYTES_BILLED:-100000000}" "
SELECT 'tenants' AS tbl, COUNT(*) AS n FROM \`${PROJECT_ID}.${BQ_DATASET}.tenants\`
UNION ALL SELECT 'onboarding_events', COUNT(*) FROM \`${PROJECT_ID}.${BQ_DATASET}.onboarding_events\`
UNION ALL SELECT 'transactions', COUNT(*) FROM \`${PROJECT_ID}.${BQ_DATASET}.transactions\`
UNION ALL SELECT 'app_releases', COUNT(*) FROM \`${PROJECT_ID}.${BQ_DATASET}.app_releases\`
UNION ALL SELECT 'support_tickets', COUNT(*) FROM \`${PROJECT_ID}.${BQ_DATASET}.support_tickets\`
ORDER BY tbl;
" | tee -a "${OUT_DIR}/row-counts.txt"
echo "Done. Next: provision authorized views via infra/setup_fitops_secure.sh"
