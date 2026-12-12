# Architecture

```mermaid
flowchart LR
  Q[NL question] --> S[Trusted caller scope]
  S --> I[Intent resolver]
  I --> KC[Knowledge Catalog LookupContext]
  I --> SCH[Observed schema]
  KC --> P[Policy resolver + local contracts]
  SCH --> G[Gemini SQL proposal]
  P --> G
  G --> V[SQLGlot AST + contract gates]
  V -->|invalid| R[One repair]
  R --> V
  V -->|still invalid| C[Canonical SQL or abstain]
  V -->|valid| D[BigQuery dry-run]
  C --> D
  D --> X[Execute on fitops_secure views]
  X --> A[Auditable GuardedAnswer]
```

## Data plane

- **Writable / raw:** `fitops` (admin only; authorized views listed on ACL)
- **Runtime readable:** `fitops_secure.{tenants,onboarding_events,transactions,app_releases}`
- **Identity:** impersonated runtime SA only (no keys; **no administrative ADC runtime fallback**)
- **Agent Skill:** portable offline audit/contracts; FitOps-oriented guarded `ask` (see `skills/contextguard/SKILL.md`)
- **Live setup:** dedicated test project provisioning in `docs/LIVE_SETUP.md`
