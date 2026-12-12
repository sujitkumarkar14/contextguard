#!/usr/bin/env bash
# Offline public-release verification (no GCP credentials required).
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
export CONTEXTGUARD_CONTEXT_MODE=fixture
python3.12 -m venv .venv
# shellcheck disable=SC1091
source .venv/bin/activate
pip install -U pip
pip install -e ".[dev]" build
ruff check src tests eval
ruff format --check src tests eval
pytest tests/unit tests/security -q
contextguard validate-contracts
mkdir -p /tmp/cg-verify-contracts
cp skills/contextguard/assets/nonfitops_contract.example.yaml /tmp/cg-verify-contracts/
printf "SELECT COUNT(DISTINCT order_id) AS c FROM sales.orders WHERE status = 'completed' AND order_date >= @start_date AND order_date < @end_date\n" >/tmp/cg-verify-good.sql
contextguard audit-sql --file /tmp/cg-verify-good.sql --metric order_count --contracts /tmp/cg-verify-contracts --dataset sales >/tmp/cg-verify-good.out
python -m build
npx --yes skills-ref validate ./skills/contextguard
echo "verify_public_release: PASS"
