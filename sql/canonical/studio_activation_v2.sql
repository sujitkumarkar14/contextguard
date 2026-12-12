-- Canonical FitOps studio_activation (policy v2)
-- Placeholders: @project_id, @dataset, @start_date, @end_date
-- Activation date = GREATEST(final required milestone ts, first succeeded charge ts)
-- Window: inclusive @start_date, exclusive @end_date

WITH production_tenants AS (
  SELECT tenant_id
  FROM `@project_id.@dataset.tenants`
  WHERE account_type = 'production'
),
events_dedup AS (
  SELECT
    tenant_id,
    milestone,
    MIN(event_ts) AS event_ts
  FROM `@project_id.@dataset.onboarding_events`
  WHERE LOWER(CAST(is_duplicate AS STRING)) != 'true'
  GROUP BY tenant_id, milestone
),
milestone_activation AS (
  SELECT
    tenant_id,
    MAX(CASE WHEN milestone IN ('signup', 'profile_complete', 'studio_live') THEN event_ts END) AS last_required_milestone_ts,
    COUNTIF(milestone IN ('signup', 'profile_complete', 'studio_live')) AS required_milestone_count
  FROM events_dedup
  GROUP BY tenant_id
),
first_payment AS (
  SELECT tenant_id, MIN(txn_ts) AS first_payment_ts
  FROM `@project_id.@dataset.transactions`
  WHERE txn_type = 'charge' AND status = 'succeeded'
  GROUP BY tenant_id
),
activated AS (
  SELECT
    m.tenant_id,
    GREATEST(m.last_required_milestone_ts, p.first_payment_ts) AS activation_date
  FROM milestone_activation m
  INNER JOIN first_payment p USING (tenant_id)
  INNER JOIN production_tenants t USING (tenant_id)
  WHERE m.required_milestone_count = 3
    AND m.last_required_milestone_ts IS NOT NULL
    AND p.first_payment_ts IS NOT NULL
)
SELECT COUNT(DISTINCT tenant_id) AS activated_studios
FROM activated
WHERE DATE(activation_date) >= @start_date
  AND DATE(activation_date) < @end_date;
