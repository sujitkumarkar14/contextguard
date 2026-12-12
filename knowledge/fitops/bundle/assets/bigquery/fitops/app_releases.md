---
type: table-context
title: fitops.app_releases
description: Mobile/app release lifecycle for FitOps studios.
verified: "2026-12-12"
---

# Table Context: `fitops.app_releases`

## Grain & Primary Key
- One row per `release_id`.

## Critical Column Semantics
- **`status`:** `draft` | `approved` | `published`.
- **`approved_at`:** Approval time; NOT publication.
- **`published_at`:** Publication time; required for app_publication metric. Approved-but-unpublished must not count.
