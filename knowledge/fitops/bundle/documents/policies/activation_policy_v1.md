---
type: knowledge-base
title: FitOps Studio Activation Policy v1
description: Versioned FitOps studio activation business policy.
verified: "2026-12-12"
---

# FitOps Studio Activation Policy v1

- **Policy ID:** `fitops-activation-policy`
- **Version:** `1`
- **Effective:** 2026-01-01 (inclusive) through 2026-07-01 (exclusive)

## Definition

A production studio is **activated** when it has completed all required onboarding milestones:

1. `signup`
2. `profile_complete`
3. `studio_live`

The **activation date** is the timestamp of the final required milestone (maximum of the three completion times), not the current `status_cd` or `enabled_at`.

## Exclusions

- `account_type` in (`demo`, `test`)
- Duplicate onboarding events (`is_duplicate = true`) are ignored; keep earliest per milestone

## Not required in v1

- Successful first payment
