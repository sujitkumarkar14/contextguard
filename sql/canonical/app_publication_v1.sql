-- Canonical FitOps app_publication (policy v1)
-- Placeholders: @project_id, @dataset, @start_date, @end_date

SELECT COUNT(DISTINCT r.release_id) AS published_apps
FROM `@project_id.@dataset.app_releases` r
INNER JOIN `@project_id.@dataset.tenants` t
  ON r.tenant_id = t.tenant_id
WHERE t.account_type = 'production'
  AND r.status = 'published'
  AND r.published_at IS NOT NULL
  AND DATE(r.published_at) >= @start_date
  AND DATE(r.published_at) < @end_date;
