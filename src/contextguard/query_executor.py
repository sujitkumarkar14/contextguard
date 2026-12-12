"""BigQuery dry-run and controlled execution under runtime identity."""

from __future__ import annotations

from datetime import date
from typing import Any

from google.cloud import bigquery

from contextguard.auth import get_runtime_credentials
from contextguard.budget import ExecutionBudget


class QueryExecutor:
    def __init__(
        self,
        *,
        project_id: str,
        runtime_sa: str | None = None,
        maximum_bytes_billed: int = 100_000_000,
        timeout_seconds: float = 60.0,
        budget: ExecutionBudget | None = None,
    ) -> None:
        self.project_id = project_id
        self.runtime_sa = runtime_sa
        self.maximum_bytes_billed = maximum_bytes_billed
        self.timeout_seconds = timeout_seconds
        self.budget = budget or ExecutionBudget()
        creds, identity = get_runtime_credentials(runtime_sa)
        self.identity = identity
        self.client = bigquery.Client(project=project_id, credentials=creds)

    def _job_config(self, *, dry_run: bool, params: dict[str, Any]) -> bigquery.QueryJobConfig:
        qparams: list[bigquery.ScalarQueryParameter] = []
        for key, value in params.items():
            if isinstance(value, date):
                qparams.append(bigquery.ScalarQueryParameter(key, "DATE", value))
            elif isinstance(value, int):
                qparams.append(bigquery.ScalarQueryParameter(key, "INT64", value))
            elif isinstance(value, float):
                qparams.append(bigquery.ScalarQueryParameter(key, "FLOAT64", value))
            else:
                qparams.append(bigquery.ScalarQueryParameter(key, "STRING", str(value)))
        return bigquery.QueryJobConfig(
            dry_run=dry_run,
            use_query_cache=False,
            maximum_bytes_billed=self.maximum_bytes_billed,
            query_parameters=qparams,
        )

    def dry_run(self, sql: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        self.budget.consume_bq(1)
        job = self.client.query(
            sql,
            job_config=self._job_config(dry_run=True, params=params or {}),
        )
        # Dry-run jobs usually complete in query(); still bound any late materialization.
        job.result(timeout=self.timeout_seconds)
        return {
            "dry_run": True,
            "total_bytes_processed": getattr(job, "total_bytes_processed", None),
            "identity": self.identity,
        }

    def execute(self, sql: str, params: dict[str, Any] | None = None) -> tuple[Any, dict[str, Any]]:
        self.budget.consume_bq(1)
        job = self.client.query(
            sql,
            job_config=self._job_config(dry_run=False, params=params or {}),
        )
        # timeout bounds job.result() wait only — not an end-to-end wall-clock deadline
        # covering client construction, submission queueing, and retries.
        rows = list(job.result(timeout=self.timeout_seconds))
        meta = {
            "dry_run": False,
            "job_id": job.job_id,
            "total_bytes_processed": job.total_bytes_processed,
            "identity": self.identity,
            "row_count": len(rows),
            "result_timeout_seconds": self.timeout_seconds,
        }
        if not rows:
            return None, meta
        # Single-cell answer preferred
        values = list(rows[0].values())
        answer = values[0] if len(values) == 1 else dict(rows[0].items())
        return answer, meta
