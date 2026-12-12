"""Bounded budget counters for Gemini and BigQuery live calls."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class ExecutionBudget:
    max_gemini: int = 30
    max_bq_jobs: int = 40
    gemini_used: int = 0
    bq_used: int = 0

    def consume_gemini(self, n: int = 1) -> None:
        if self.gemini_used + n > self.max_gemini:
            raise RuntimeError(f"Gemini budget exceeded ({self.gemini_used}/{self.max_gemini})")
        self.gemini_used += n

    def consume_bq(self, n: int = 1) -> None:
        if self.bq_used + n > self.max_bq_jobs:
            raise RuntimeError(f"BigQuery job budget exceeded ({self.bq_used}/{self.max_bq_jobs})")
        self.bq_used += n
