---
type: concept
title: FitOps App Publication
description: Count of published app releases in a reporting window.
verified: "2026-12-12"
---

# App Publication

Count distinct `release_id` where:

- tenant `account_type = 'production'`
- `status = 'published'`
- `published_at` is not null
- `DATE(published_at)` in reporting window (inclusive start, exclusive end)

Approved-but-unpublished releases do not count.
