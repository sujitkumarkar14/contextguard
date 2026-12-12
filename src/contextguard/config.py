"""Configuration loading for ContextGuard."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    project_id: str | None = None
    bq_location: str = "US"
    kc_location: str = "us"
    context_mode: str = "fixture"
    gemini_model: str = "gemini-3-flash-preview"
    gemini_location: str = "global"
    runtime_sa: str | None = None
    fitops_dataset: str = "fitops_secure"
    fitops_raw_dataset: str = "fitops"
    fitops_context_set: str = "fitops-business-context"
    maximum_bytes_billed: int = 100_000_000
    query_timeout_seconds: float = 60.0
    gemini_timeout_seconds: float = 120.0
    contracts_dir: Path = ROOT / "contracts"
    max_gemini: int = 110
    max_bq_jobs: int = 200

    @classmethod
    def from_env(cls, env_file: Path | None = None) -> Settings:
        load_dotenv(env_file or (ROOT / ".env"), override=False)
        return cls(
            project_id=os.getenv("GOOGLE_CLOUD_PROJECT") or os.getenv("PROJECT_ID"),
            bq_location=os.getenv("BQ_LOCATION", "US"),
            kc_location=os.getenv("KC_LOCATION", "us"),
            context_mode=os.getenv("CONTEXTGUARD_CONTEXT_MODE", "fixture"),
            gemini_model=os.getenv("GEMINI_MODEL", "gemini-3-flash-preview"),
            gemini_location=os.getenv("GOOGLE_CLOUD_LOCATION", "global"),
            runtime_sa=os.getenv("CONTEXTGUARD_RUNTIME_SA"),
            fitops_dataset=os.getenv("FITOPS_DATASET", "fitops_secure"),
            fitops_raw_dataset=os.getenv("FITOPS_RAW_DATASET", "fitops"),
            fitops_context_set=os.getenv("FITOPS_CONTEXT_SET", "fitops-business-context"),
            maximum_bytes_billed=int(os.getenv("BQ_MAXIMUM_BYTES_BILLED", "100000000")),
            query_timeout_seconds=float(os.getenv("QUERY_TIMEOUT_SECONDS", "60")),
            gemini_timeout_seconds=float(os.getenv("GEMINI_TIMEOUT_SECONDS", "120")),
            max_gemini=int(os.getenv("CONTEXTGUARD_MAX_GEMINI", "110")),
            max_bq_jobs=int(os.getenv("CONTEXTGUARD_MAX_BQ_JOBS", "200")),
        )
