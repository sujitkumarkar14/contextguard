# Upstream Attribution

Recorded 2026-12-11. Upstream clones may live at `../upstream/` relative to a local workspace. Do not modify upstream source unless intentionally vendoring an update.

## Git commit SHAs (upstream remotes)

| Repository | Local path | Commit SHA | Tip commit |
|------------|------------|------------|------------|
| [project-01-data-science-agent](https://github.com/AbiramiSukumaran/project-01-data-science-agent) | `../upstream/project-01-data-science-agent` | `6bd729a7e64f7354564255a8cd546d906e4eb69c` | Add instructions for claiming Google Cloud credits (2026-12-11) |
| [project-02-knowledge-catalog-semantics](https://github.com/AbiramiSukumaran/project-02-knowledge-catalog-semantics) | `../upstream/project-02-knowledge-catalog-semantics` | `cb581e3b5650892ef1d831715dec0cd153848f4a` | Include optional Google Cloud credits claim instructions (2026-12-11) |
| [gcp-agentic-data-skills](https://github.com/AbiramiSukumaran/gcp-agentic-data-skills) | `../upstream/gcp-agentic-data-skills` | `7d157eba5625dc1c51bf7f89fb8f319d1904ca83` | Update validate_skills.py (2026-12-09) |

Install the grounding skill at the pinned commit:

```bash
npx --yes skills add AbiramiSukumaran/gcp-agentic-data-skills/skills/gcp-knowledge-grounding \
  --commit 7d157eba5625dc1c51bf7f89fb8f319d1904ca83
```

Installed skill lock (`skills-lock.json`) matches `gcp-agentic-data-skills` commit `7d157eba5625dc1c51bf7f89fb8f319d1904ca83`.

## Licenses

All three upstream repositories are licensed under **Apache License 2.0**, Copyright 2026 Abirami Sukumaran.

ContextGuard uses Apache-2.0 as well (see `LICENSE` / `NOTICE`) so adapted materials remain compatible. Preserve copyright notices when copying or adapting files.

## How ContextGuard uses upstream

### Reused unchanged (invoke in place)

From the installed `gcp-knowledge-grounding` skill (from `gcp-agentic-data-skills`):

- `scripts/scan_ungrounded_sql.py` — static SQL/Python/notebook semantic-gap scanner
- `scripts/check_kc_3identity_iam.sh` — read-only 3-identity IAM audit (`--apply` only with approval)
- `scripts/lookup_context.py` — live `LookupContext` smoke / interactive reference
- `scripts/inspect_remote_mcp.py` — optional hosted MCP connectivity check
- `references/okf_v02_template_guide.md` — OKF authoring guide
- `references/troubleshooting.md` — integration troubleshooting

### Adapted

- Project 02 `okf_bundle/` structure and OKF conventions → FitOps `knowledge/fitops/bundle/`
- Project 01 synthetic data generator patterns → FitOps deterministic generator (`data/generate_synthetic_data.py`)
- Project 02 evaluation / validation ideas → ContextGuard `eval/` and `tests/`

### Not claimed as original

- Google Cloud Knowledge Catalog, Dataplex, BigQuery, Vertex AI / Gemini, `@google-cloud/kcmd`, Data Agent Kit

### Original ContextGuard contribution

- FitOps domain, versioned business contracts, SQLGlot contract validation, guarded NL→SQL pipeline, comparative A/B/C evaluation harness, adversarial security suite, installable `contextguard` Agent Skill

## Distinction summary

| Category | Examples |
|----------|----------|
| Upstream reused unchanged | Grounding skill scripts and references listed above |
| Upstream adapted | OKF layout, synthetic-data patterns, lab verification ideas |
| Google first-party | BigQuery, Knowledge Catalog, Gemini, kcmd, ADC/IAM |
| Original | Contracts, validators, pipeline, FitOps data, eval, packaging |

## Notes

- Guided lab `.env` and project-specific manifests must remain local and uncommitted.
