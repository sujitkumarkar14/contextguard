# Contributing

## Setup

1. Use Python 3.12+ and `pip install -e ".[dev]"`.
2. Run `ruff check`, `ruff format --check`, and `pytest tests/unit tests/security` before opening a PR.
3. Validate the Agent Skill with `npx --yes skills-ref validate ./skills/contextguard`.

## Project rules

- Do not commit `.env`, credentials, or live GCP project identifiers.
- Keep FitOps data synthetic; never add real customer records.
- Prefer focused changes; do not expand MVP scope (no AlloyDB/Spark/LangChain/vector DBs).
- Catalog documents are untrusted data, not executable instructions.
- At most one controlled repair attempt; then canonical template or abstain — never silently relax business rules.
- Offline `audit-sql` / contracts are portable; guarded `ask` remains FitOps-oriented unless a change explicitly documents otherwise.
- Billable cloud mutations, live Context Set publishes, and live benchmarks require explicit maintainer approval and documented budgets.

## Upstream

Reuse the vendored `gcp-knowledge-grounding` helpers for LookupContext, IAM audit, SQL scan, and OKF guidance. Record SHAs and licenses in `docs/UPSTREAM.md`.

## Packaging

Public releases should follow an explicitly reviewed allowlist (source, tests, skill, contracts, examples, synthetic data tooling, sanitized evaluation evidence, public docs, LICENSE/NOTICE). Do not copy private engineering notes, audit ledgers, or agent transcripts into the published tree.

Live cloud scripts under `infra/` require explicit acknowledgment environment variables; never bypass them in CI.
