-- Canonical FitOps net_revenue (policy v1)
-- Placeholders: @project_id, @dataset, @start_date, @end_date

SELECT
  ROUND(
    SUM(
      CASE
        WHEN txn_type = 'charge' THEN amount
        WHEN txn_type IN ('refund', 'chargeback') THEN -amount
        ELSE 0
      END
    ),
    2
  ) AS net_revenue_usd
FROM `@project_id.@dataset.transactions` txn
INNER JOIN `@project_id.@dataset.tenants` t
  ON txn.tenant_id = t.tenant_id
WHERE t.account_type = 'production'
  AND txn.status = 'succeeded'
  AND DATE(txn.txn_ts) >= @start_date
  AND DATE(txn.txn_ts) < @end_date;
