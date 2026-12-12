-- Invalid FitOps example: missing production filter and payment predicates.
SELECT COUNT(DISTINCT tenant_id) AS activated_studios
FROM fitops_secure.onboarding_events
WHERE DATE(event_ts) >= @start_date
  AND DATE(event_ts) < @end_date;
