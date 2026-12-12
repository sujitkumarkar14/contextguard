---
type: table-context
title: fitops.transactions
description: Monetary ledger of charges, refunds, and chargebacks.
verified: "2026-12-12"
---

# Table Context: `fitops.transactions`

## Grain & Primary Key
- One row per `txn_id`.

## Critical Column Semantics
- **`txn_type`:** `charge` | `refund` | `chargeback`.
- **`status`:** Only `succeeded` rows participate in net revenue and activation payment checks.
- **`amount`:** NUMERIC; use exact decimal arithmetic.
- First successful payment for activation v2 = MIN(`txn_ts`) where `txn_type='charge'` AND `status='succeeded'`.
