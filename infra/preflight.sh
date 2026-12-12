#!/usr/bin/env bash
# ContextGuard read-only preflight.
# Does NOT create cloud resources, enable APIs, or mutate IAM.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ARTIFACT_DIR="${ROOT}/artifacts/local/preflight"
mkdir -p "${ARTIFACT_DIR}"
REPORT="${ARTIFACT_DIR}/preflight-report.txt"
JSON_REPORT="${ARTIFACT_DIR}/preflight-report.json"

: > "${REPORT}"
log() { printf '%s\n' "$*" | tee -a "${REPORT}"; }

PASS=0
FAIL=0
WARN=0
BLOCK=0

check_pass() { PASS=$((PASS + 1)); log "PASS: $1"; }
check_fail() { FAIL=$((FAIL + 1)); log "FAIL: $1"; }
check_warn() { WARN=$((WARN + 1)); log "WARN: $1"; }
check_block() { BLOCK=$((BLOCK + 1)); log "BLOCKED: $1"; }

log "=== ContextGuard Preflight (read-only) ==="
log "timestamp_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
log "repo_root=${ROOT}"
log ""

# --- Local toolchain ---
log "--- Local toolchain ---"
if command -v git >/dev/null 2>&1; then
  check_pass "git=$(git --version)"
else
  check_fail "git missing"
fi

if [[ -x "${ROOT}/.venv/bin/python" ]]; then
  PYVER="$("${ROOT}/.venv/bin/python" --version 2>&1)"
  case "${PYVER}" in
    *"3.12"*|*"3.13"*) check_pass "venv python=${PYVER}" ;;
    *) check_fail "venv python unexpected: ${PYVER}" ;;
  esac
else
  check_fail "project .venv missing; create with: python3.12 -m venv .venv"
fi

if command -v node >/dev/null 2>&1; then
  NODE_VER="$(node --version)"
  # kcmd requires Node 22.12+
  NODE_MAJOR="${NODE_VER#v}"
  NODE_MAJOR="${NODE_MAJOR%%.*}"
  if [[ "${NODE_MAJOR}" -ge 22 ]]; then
    check_pass "node=${NODE_VER}"
  else
    check_fail "node=${NODE_VER} (need >= 22.12 for @google-cloud/kcmd)"
  fi
else
  check_fail "node missing"
fi

if command -v gcloud >/dev/null 2>&1; then
  check_pass "gcloud present"
else
  check_fail "gcloud missing"
fi

if command -v bq >/dev/null 2>&1; then
  check_pass "bq present"
else
  check_fail "bq missing"
fi

# --- Repository layout / skills ---
log ""
log "--- Repository & skills ---"
SKILL_MD="${ROOT}/.agents/skills/gcp-knowledge-grounding/SKILL.md"
if [[ -f "${SKILL_MD}" ]]; then
  check_pass "gcp-knowledge-grounding SKILL.md readable"
else
  check_fail "gcp-knowledge-grounding SKILL.md missing"
fi

for script in scan_ungrounded_sql.py check_kc_3identity_iam.sh lookup_context.py; do
  path="${ROOT}/.agents/skills/gcp-knowledge-grounding/scripts/${script}"
  if [[ -f "${path}" ]]; then
    check_pass "upstream script present: ${script}"
  else
    check_fail "upstream script missing: ${script}"
  fi
done

UPSTREAM_PARENT="$(cd "${ROOT}/.." && pwd)/upstream"
for repo in project-01-data-science-agent project-02-knowledge-catalog-semantics gcp-agentic-data-skills; do
  if [[ -d "${UPSTREAM_PARENT}/${repo}/.git" ]] || [[ -d "${UPSTREAM_PARENT}/${repo}" ]]; then
    SHA="$(git -C "${UPSTREAM_PARENT}/${repo}" rev-parse HEAD 2>/dev/null || echo unknown)"
    check_pass "upstream ${repo} @ ${SHA}"
  else
    check_fail "upstream missing: ${repo}"
  fi
done

for lic_repo in project-01-data-science-agent project-02-knowledge-catalog-semantics gcp-agentic-data-skills; do
  if [[ -f "${UPSTREAM_PARENT}/${lic_repo}/LICENSE" ]]; then
    if grep -q "Apache License" "${UPSTREAM_PARENT}/${lic_repo}/LICENSE"; then
      check_pass "license Apache-2.0: ${lic_repo}"
    else
      check_warn "LICENSE present but not recognized as Apache-2.0: ${lic_repo}"
    fi
  else
    check_fail "LICENSE missing: ${lic_repo}"
  fi
done

# --- Secrets hygiene ---
log ""
log "--- Secrets hygiene ---"
if git -C "${ROOT}" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  if git -C "${ROOT}" ls-files | grep -E '(^\.env$|credentials|service-account.*\.json)' >/dev/null 2>&1; then
    check_fail "tracked sensitive-looking paths detected"
  else
    check_pass "no tracked .env/credentials paths"
  fi
else
  check_warn "git metadata incomplete"
fi

if [[ -f "${ROOT}/.env" ]]; then
  check_warn ".env exists locally (ok if gitignored)"
else
  check_pass ".env not present yet (copy from .env.example after project approval)"
fi

# --- Auth / project (read-only; never mutate) ---
log ""
log "--- GCP auth & project (read-only) ---"
ACTIVE_ACCOUNT=""
if ACTIVE_ACCOUNT="$(gcloud config get-value account 2>/dev/null)"; then
  if [[ -n "${ACTIVE_ACCOUNT}" && "${ACTIVE_ACCOUNT}" != "(unset)" ]]; then
    check_pass "active gcloud account=${ACTIVE_ACCOUNT}"
  else
    check_block "no active gcloud account — run: gcloud auth login"
  fi
else
  check_block "unable to read gcloud account"
fi

DEFAULT_PROJECT="$(gcloud config get-value project 2>/dev/null || true)"
log "gcloud_default_project=${DEFAULT_PROJECT}"

APPROVED_PROJECT="${GOOGLE_CLOUD_PROJECT:-${PROJECT_ID:-}}"
if [[ -z "${APPROVED_PROJECT}" ]]; then
  check_block "GOOGLE_CLOUD_PROJECT / PROJECT_ID not set — refuse to assume gcloud default is approved"
  log "candidates (list only): run gcloud projects list"
else
  if gcloud projects describe "${APPROVED_PROJECT}" >/dev/null 2>&1; then
    check_pass "approved project reachable: ${APPROVED_PROJECT}"
    BILLING="$(gcloud billing projects describe "${APPROVED_PROJECT}" --format='value(billingEnabled)' 2>/dev/null || echo unknown)"
    if [[ "${BILLING}" == "True" || "${BILLING}" == "true" ]]; then
      check_pass "billing enabled on ${APPROVED_PROJECT}"
    else
      check_block "billing not enabled on ${APPROVED_PROJECT}"
    fi
  else
    check_block "approved project not reachable: ${APPROVED_PROJECT}"
  fi
fi

if gcloud auth application-default print-access-token >/dev/null 2>&1; then
  check_pass "Application Default Credentials available"
else
  check_block "ADC missing — run: gcloud auth application-default login"
fi

# --- Optional: static scanner smoke (local, no cloud) ---
log ""
log "--- Upstream static scanner smoke ---"
SCANNER="${ROOT}/.agents/skills/gcp-knowledge-grounding/scripts/scan_ungrounded_sql.py"
SCAN_OUT="${ARTIFACT_DIR}/scan_ungrounded_sql.out"
if [[ -f "${SCANNER}" ]]; then
  if python3 "${SCANNER}" --path "${ROOT}" >"${SCAN_OUT}" 2>&1; then
    check_pass "scan_ungrounded_sql.py completed (see ${SCAN_OUT})"
  else
    check_fail "scan_ungrounded_sql.py failed (see ${SCAN_OUT})"
  fi
else
  check_fail "scanner script missing"
fi

# --- Optional IAM audit when project + principal provided ---
log ""
log "--- Upstream IAM audit (read-only) ---"
IAM_SCRIPT="${ROOT}/.agents/skills/gcp-knowledge-grounding/scripts/check_kc_3identity_iam.sh"
IAM_OUT="${ARTIFACT_DIR}/check_kc_3identity_iam.out"
if [[ -n "${APPROVED_PROJECT}" && -n "${PRINCIPAL_EMAIL:-}" ]]; then
  if bash "${IAM_SCRIPT}" \
      --project "${APPROVED_PROJECT}" \
      --principal "user:${PRINCIPAL_EMAIL}" \
      --sa-name "kc-enrichment-sa" \
      >"${IAM_OUT}" 2>&1; then
    check_pass "check_kc_3identity_iam.sh read-only completed"
  else
    # Script may exit non-zero when roles missing; still evidence for discovery
    check_warn "check_kc_3identity_iam.sh exited non-zero (see ${IAM_OUT}) — expected until IAM applied"
  fi
else
  check_block "skip IAM audit until PROJECT_ID and PRINCIPAL_EMAIL are set"
fi

log ""
log "=== Summary ==="
log "PASS=${PASS} FAIL=${FAIL} WARN=${WARN} BLOCKED=${BLOCK}"
log "NOTE: This preflight creates no cloud resources."

# Machine-readable summary
cat >"${JSON_REPORT}" <<EOF
{
  "timestamp_utc": "$(date -u +%Y-%m-%dT%H:%M:%SZ)",
  "pass": ${PASS},
  "fail": ${FAIL},
  "warn": ${WARN},
  "blocked": ${BLOCK},
  "approved_project_set": $([ -n "${APPROVED_PROJECT}" ] && echo true || echo false),
  "default_project": "${DEFAULT_PROJECT}",
  "active_account": "${ACTIVE_ACCOUNT}",
  "report_text": "artifacts/local/preflight/preflight-report.txt"
}
EOF

if [[ "${FAIL}" -gt 0 ]]; then
  exit 1
fi
# BLOCKED without FAIL is a soft gate (continue local work)
exit 0
