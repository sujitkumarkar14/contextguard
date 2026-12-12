---
type: knowledge-base
title: FitOps Studio Activation Policy v2
description: Versioned FitOps studio activation business policy.
verified: "2026-12-12"
---

# FitOps Studio Activation Policy v2

- **Policy ID:** `fitops-activation-policy`
- **Version:** `2`
- **Effective:** 2026-07-01 (inclusive), open-ended

## Definition

A production studio is **activated** when it has completed all v1 milestones **and** recorded a successful first payment (`txn_type = charge` AND `status = succeeded`).

The **activation date** is the later of:

- the final required milestone completion time, and
- the first successful payment timestamp.

## Reporting windows

Inclusive start date, exclusive end date on the activation date (UTC calendar date).

## Historical handling

For event-time selection, apply the policy version effective on the activation date. Do not silently apply v2 to pre-2026-07-01 activations. Explicit version requests may compute under a named version for audit, but must be labeled.
