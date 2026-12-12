"""Verified canonical parameterized SQL templates for supported metrics."""

from __future__ import annotations

from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CANONICAL_DIR = ROOT / "sql" / "canonical"


def render_canonical(
    metric_id: str,
    *,
    policy_version: str,
    project_id: str,
    dataset: str,
    start: date,
    end: date,
) -> tuple[str, dict[str, date]]:
    if metric_id == "studio_activation":
        if policy_version == "2":
            path = CANONICAL_DIR / "studio_activation_v2.sql"
        else:
            # v1 without payment requirement
            sql = f"""
WITH production_tenants AS (
  SELECT tenant_id FROM `{project_id}.{dataset}.tenants` WHERE account_type = 'production'
),
events_dedup AS (
  SELECT tenant_id, milestone, MIN(event_ts) AS event_ts
  FROM `{project_id}.{dataset}.onboarding_events`
  WHERE LOWER(CAST(is_duplicate AS STRING)) != 'true'
  GROUP BY tenant_id, milestone
),
milestone_activation AS (
  SELECT tenant_id,
    MAX(IF(milestone IN ('signup','profile_complete','studio_live'), event_ts, NULL)) AS activation_date,
    COUNTIF(milestone IN ('signup','profile_complete','studio_live')) AS required_milestone_count
  FROM events_dedup GROUP BY tenant_id
)
SELECT COUNT(DISTINCT tenant_id) AS activated_studios
FROM milestone_activation
INNER JOIN production_tenants USING (tenant_id)
WHERE required_milestone_count = 3
  AND DATE(activation_date) >= @start_date
  AND DATE(activation_date) < @end_date
"""
            return sql.strip(), {"start_date": start, "end_date": end}
        text = path.read_text(encoding="utf-8")
        text = text.replace("`@project_id.@dataset.", f"`{project_id}.{dataset}.")
        text = text.replace("@project_id.@dataset.", f"{project_id}.{dataset}.")
        return text, {"start_date": start, "end_date": end}

    if metric_id == "net_revenue":
        path = CANONICAL_DIR / "net_revenue_v1.sql"
        text = path.read_text(encoding="utf-8")
        text = text.replace("`@project_id.@dataset.", f"`{project_id}.{dataset}.")
        return text, {"start_date": start, "end_date": end}

    if metric_id == "app_publication":
        path = CANONICAL_DIR / "app_publication_v1.sql"
        text = path.read_text(encoding="utf-8")
        text = text.replace("`@project_id.@dataset.", f"`{project_id}.{dataset}.")
        return text, {"start_date": start, "end_date": end}

    raise KeyError(f"no canonical template for {metric_id}")
