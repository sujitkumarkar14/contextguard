# FitOps walkthrough (example domain)

Synthetic multi-tenant fitness SaaS used in Skill Ville demos.

## Typical controls (independent goldens; do not hardcode into runtime)

November 2026 activations (policy v2), net revenue, published apps — verify via live ask or canonical SQL under runtime SA.

## Layout

- Contracts: `contracts/`
- Canonical SQL: `sql/canonical/`
- Knowledge fixtures: `knowledge/fitops/bundle/`
- Goldens: `eval/golden_cases.jsonl`

## Demo sequence

1. `contextguard doctor`
2. `validate-contracts`
3. `ask` three November questions (live mode + approved project)
4. `audit-sql` on a DELETE sample → reject
5. Show view vs base-table access evidence if discussing security
