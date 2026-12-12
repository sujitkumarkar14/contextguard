#!/usr/bin/env bash
# Provision fitops_secure authorized views and narrow runtime SA data access.
# Mutates dataset ACLs and may remove IAM bindings — requires explicit acknowledgment.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
# shellcheck disable=SC1091
[[ -f "$ROOT/.env" ]] && set -a && source "$ROOT/.env" && set +a

PROJECT="${GOOGLE_CLOUD_PROJECT:-${PROJECT_ID:-}}"
if [[ -z "${PROJECT}" ]]; then
  echo "Set GOOGLE_CLOUD_PROJECT or PROJECT_ID to your dedicated test project." >&2
  exit 1
fi
if [[ -z "${CONTEXTGUARD_ALLOW_SECURE_SETUP:-}" ]]; then
  echo "Refusing: set CONTEXTGUARD_ALLOW_SECURE_SETUP=1 after reviewing ACL/IAM effects." >&2
  exit 2
fi
if [[ "${CONTEXTGUARD_CONFIRM_PROJECT:-}" != "${PROJECT}" ]]; then
  echo "Refusing: set CONTEXTGUARD_CONFIRM_PROJECT=${PROJECT} to acknowledge the destination project." >&2
  exit 2
fi
SA="${CONTEXTGUARD_RUNTIME_SA:-contextguard-runtime@${PROJECT}.iam.gserviceaccount.com}"
RAW_DATASET="${FITOPS_RAW_DATASET:-fitops}"
SECURE_DATASET="${FITOPS_DATASET:-fitops_secure}"
OUT="${ROOT}/artifacts/local/fitops-secure"
mkdir -p "$OUT"

echo "PROJECT=$PROJECT SA=$SA" | tee "$OUT/provision.log"

# 1) Create dataset + views as admin (ADC)
SQL_FILE="$OUT/fitops_secure_views.rendered.sql"
sed "s/@PROJECT@/${PROJECT}/g" "$ROOT/infra/fitops_secure_views.sql" > "$SQL_FILE"
bq query --project_id="$PROJECT" --use_legacy_sql=false --location=US < "$SQL_FILE" \
  2>&1 | tee "$OUT/create-views.out"

# 2) Authorize each view on source dataset fitops
for VIEW in tenants onboarding_events transactions app_releases; do
  echo "Authorizing view fitops_secure.$VIEW on fitops" | tee -a "$OUT/provision.log"
  bq update \
    --source_dataset="${PROJECT}:fitops" \
    --source_table="${VIEW}" \
    --view_definition=unused \
    2>&1 | tee -a "$OUT/authorize-views.out" || true
  # Preferred: dataset access entry for the view
  bq show --format=prettyjson "${PROJECT}:fitops" > "$OUT/fitops-acl-before-auth.json" || true
done

# Use Python for reliable authorized-view ACL updates
python3 - <<'PY' | tee -a "$OUT/provision.log"
import json, os, subprocess
from google.cloud import bigquery

project = os.environ["GOOGLE_CLOUD_PROJECT"]
client = bigquery.Client(project=project)
ds = client.get_dataset(f"{project}.fitops")
views = ["tenants", "onboarding_events", "transactions", "app_releases"]
existing = list(ds.access_entries)
# Drop prior authorized entries for these views
filtered = []
for e in existing:
    if e.entity_type == "view" and getattr(e, "entity_id", None):
        # entity_id may be dict-like
        eid = e.entity_id
        if isinstance(eid, dict) and eid.get("datasetId") == "fitops_secure" and eid.get("tableId") in views:
            continue
    filtered.append(e)
for v in views:
    filtered.append(
        bigquery.AccessEntry(
            role=None,
            entity_type="view",
            entity_id={"projectId": project, "datasetId": "fitops_secure", "tableId": v},
        )
    )
ds.access_entries = filtered
client.update_dataset(ds, ["access_entries"])
print(json.dumps({"authorized_views": views, "access_count": len(filtered)}))
# Grant runtime READER on fitops_secure only
secure = client.get_dataset(f"{project}.fitops_secure")
sa = os.environ.get("CONTEXTGUARD_RUNTIME_SA") or f"contextguard-runtime@{project}.iam.gserviceaccount.com"
sec_entries = list(secure.access_entries)
# remove prior SA reader then add
sec_entries = [
    e for e in sec_entries
    if not (e.entity_type == "userByEmail" and e.entity_id == sa and e.role == "READER")
]
sec_entries.append(bigquery.AccessEntry(role="READER", entity_type="userByEmail", entity_id=sa))
secure.access_entries = sec_entries
client.update_dataset(secure, ["access_entries"])
print(json.dumps({"fitops_secure_reader": sa}))

# Remove runtime READER from fitops AND drop projectReaders/projectWriters
# (projectReaders was observed to still permit runtime base-table reads after
# project-level dataViewer removal).
base = client.get_dataset(f"{project}.fitops")
base_entries = []
for e in base.access_entries:
    if e.entity_type == "userByEmail" and e.entity_id == sa:
        continue
    if e.entity_type == "specialGroup" and e.entity_id in {"projectReaders", "projectWriters"}:
        continue
    base_entries.append(e)
# Ensure authorized views remain
have = {
    (e.entity_id.get("tableId") if isinstance(e.entity_id, dict) else None)
    for e in base_entries
    if e.entity_type == "view"
}
for v in views:
    if v not in have:
        base_entries.append(
            bigquery.AccessEntry(
                role=None,
                entity_type="view",
                entity_id={"projectId": project, "datasetId": "fitops_secure", "tableId": v},
            )
        )
base.access_entries = base_entries
client.update_dataset(base, ["access_entries"])
print(json.dumps({"fitops_acl_hardened": True, "runtime_reader_removed": sa}))
PY

# 3) Remove project-level dataViewer from runtime SA
echo "Removing roles/bigquery.dataViewer from $SA" | tee -a "$OUT/provision.log"
gcloud projects remove-iam-policy-binding "$PROJECT" \
  --member="serviceAccount:${SA}" \
  --role="roles/bigquery.dataViewer" \
  --condition=None \
  2>&1 | tee "$OUT/remove-dataViewer.out" || \
gcloud projects remove-iam-policy-binding "$PROJECT" \
  --member="serviceAccount:${SA}" \
  --role="roles/bigquery.dataViewer" \
  2>&1 | tee -a "$OUT/remove-dataViewer.out"

# 4) After-state
{
  echo "=== AFTER project IAM ==="
  gcloud projects get-iam-policy "$PROJECT" \
    --flatten="bindings[].members" \
    --filter="bindings.members:serviceAccount:${SA}" \
    --format="table(bindings.role)"
  echo "=== AFTER fitops access ==="
  bq show --format=prettyjson "${PROJECT}:fitops" | python3 -c 'import json,sys; d=json.load(sys.stdin); print(json.dumps(d.get("access"), indent=2))'
  echo "=== AFTER fitops_secure access ==="
  bq show --format=prettyjson "${PROJECT}:fitops_secure" | python3 -c 'import json,sys; d=json.load(sys.stdin); print(json.dumps(d.get("access"), indent=2))'
  echo "=== fitops_secure tables ==="
  bq ls -n 20 "${PROJECT}:fitops_secure"
} | tee "$OUT/after-iam.txt"

echo "DONE" | tee -a "$OUT/provision.log"
