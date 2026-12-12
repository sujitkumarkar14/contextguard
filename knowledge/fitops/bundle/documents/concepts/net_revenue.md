---
type: concept
title: FitOps Net Revenue
description: Official net revenue formula for production tenants.
verified: "2026-12-12"
---

# Net Revenue

For production tenants only:

`SUM(succeeded charges) - SUM(succeeded refunds) - SUM(succeeded chargebacks)`

Reporting window applies to `txn_ts` with inclusive start and exclusive end.
Pending/failed transactions are excluded.
