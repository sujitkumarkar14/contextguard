# Upstream: gcp-knowledge-grounding

ContextGuard **composes** with Abirami’s Knowledge Catalog grounding skill; it does not replace it.

## Use upstream for

- Scanning repos for ungrounded SQL / coded columns (`scripts/scan_ungrounded_sql.py`)
- 3-identity IAM audit (`scripts/check_kc_3identity_iam.sh`)
- LookupContext / search (`scripts/lookup_context.py`)
- Remote MCP inspect (`scripts/inspect_remote_mcp.py`)
- OKF v0.2 authoring guidance (`references/okf_v02_template_guide.md`)

## Use ContextGuard for

- Versioned business **contracts** (Pydantic/YAML)
- Deterministic SQLGlot **semantic** validation vs contracts
- Guarded ask pipeline (repair / canonical / abstain)
- Regression / comparative evaluation harness

## Location rules

Knowledge Catalog paths use **lowercase** locations (`us` for BQ `US`).

## After LookupContext

Pass retrieved policy text into ContextGuard as untrusted grounding. Validate SQL with `audit-sql` or the full pipeline—do not trust model claims that “policy was applied.”
