---
type: table-context
title: fitops.tenants
description: Multi-tenant studio accounts for FitOps SaaS.
verified: "2026-12-12"
---

# Table Context: `fitops.tenants`

## Grain & Primary Key
- One row per `tenant_id`.

## Critical Column Semantics
- **`account_type`:** `production` | `demo` | `test`. Business metrics MUST exclude demo/test.
- **`status_cd`:** Ambiguous legacy codes (`A`/`I`/`P`/`D`). Do NOT use as activation authority.
- **`enabled_at`:** Account enabled timestamp; enabled ≠ activated.
- **`access_scope`:** `tenant_self` | `region_na` | `region_eu` | `global_ops`.
