---
type: context-set
title: FitOps Business Context Set
description: Authoritative semantic context for FitOps multi-tenant fitness SaaS activation, revenue, and app publication metrics.
status: active
verified: "2026-12-12"
sources:
  - contracts/activation/studio_activation_v1.yaml
  - contracts/activation/studio_activation_v2.yaml
  - contracts/revenue/net_revenue_v1.yaml
  - contracts/app_publication/app_publication_v1.yaml
---

# FitOps Business Context — Root Router

Use this context set when answering analytical questions on the `fitops` BigQuery dataset.

## Navigation
- **[Data Assets Index](./assets.md)** — Table grain, joins, and semantic traps.
- **[Domain Concepts & Policies Index](./documents.md)** — Versioned activation, net revenue, and app publication policies.

## Critical Guardrails
1. Exclude `account_type` in (`demo`, `test`) from business metrics.
2. Activation date is the completion time of the final required condition, not `status_cd` / `enabled_at`.
3. Policy v1 (effective 2026-01-01 to 2026-07-01 exclusive): milestones signup + profile_complete + studio_live.
4. Policy v2 (effective 2026-07-01+): v1 milestones **plus** successful first payment (`txn_type=charge` AND `status=succeeded`).
5. Reporting windows use inclusive start and exclusive end dates (UTC).
6. Net revenue = succeeded charges − succeeded refunds − succeeded chargebacks (exact decimal).
7. App publication counts `status=published` with non-null `published_at` only (approved-but-unpublished does not count).
8. Deduplicate onboarding events (`is_duplicate=true` ignored; keep earliest per tenant+milestone).
