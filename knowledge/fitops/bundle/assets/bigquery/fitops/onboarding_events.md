---
type: table-context
title: fitops.onboarding_events
description: Onboarding milestone events; may contain duplicates.
verified: "2026-12-12"
---

# Table Context: `fitops.onboarding_events`

## Grain & Primary Key
- One row per `event_id`; logical grain is tenant + milestone after dedupe.

## Critical Column Semantics
- **`milestone`:** `signup`, `profile_complete`, `first_class_scheduled`, `studio_live`, `payment_method_added`.
- **`is_duplicate`:** When `true`, ignore for activation calculations; keep earliest event per tenant+milestone.
- Required activation milestones (v1/v2): signup, profile_complete, studio_live.
