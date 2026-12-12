"""Knowledge Catalog context retrieval adapter with identity-scoped cache."""

from __future__ import annotations

import hashlib
import json
import os
import random
import subprocess
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from urllib import error, request

from contextguard.context_cache import CacheKey, ContextCache


@dataclass
class RetrievedContext:
    mode: str  # "live" | "fixture"
    project_id: str | None
    location: str
    entries: list[str] = field(default_factory=list)
    provenance: list[str] = field(default_factory=list)
    retrieved_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    context_budget_chars: int = 6000


class ContextClient:
    def __init__(
        self,
        *,
        project_id: str | None,
        location: str = "us",
        mode: str = "fixture",
        fixture_dir: Path | None = None,
        runtime_sa: str | None = None,
        cache: ContextCache | None = None,
        cache_ttl_seconds: int = 300,
        max_retries: int = 3,
        overall_deadline_seconds: float = 45.0,
        context_set: str = "fitops-business-context",
    ) -> None:
        if mode not in {"live", "fixture"}:
            raise ValueError("mode must be live or fixture")
        self.project_id = project_id
        self.location = location.strip().lower()
        self.mode = mode
        self.fixture_dir = fixture_dir
        self.runtime_sa = runtime_sa or os.getenv("CONTEXTGUARD_RUNTIME_SA")
        self.cache = cache if cache is not None else ContextCache(ttl_seconds=cache_ttl_seconds)
        self.max_retries = max_retries
        self.overall_deadline_seconds = overall_deadline_seconds
        self.context_set = context_set

    def _cache_key(self, resources: list[str], *, version_tag: str = "default") -> CacheKey:
        return CacheKey(
            project_id=self.project_id or "",
            location=self.location,
            identity=self.runtime_sa or "runtime_sa_unset",
            resources=tuple(sorted(resources)),
            context_set=self.context_set,
            version_tag=version_tag,
        )

    def lookup_for_tables(
        self,
        tables: list[str],
        *,
        budget: int = 6000,
        allow_stale_on_429: bool = True,
        version_tag: str | None = None,
        force_refresh: bool = False,
    ) -> RetrievedContext:
        if self.mode == "fixture":
            texts: list[str] = []
            provenance: list[str] = ["mode=fixture"]
            if self.fixture_dir and self.fixture_dir.exists():
                for path in sorted(self.fixture_dir.rglob("*.md")):
                    texts.append(path.read_text(encoding="utf-8"))
                    provenance.append(str(path))
            joined = "\n\n".join(texts)[:budget]
            return RetrievedContext(
                mode="fixture",
                project_id=self.project_id,
                location=self.location,
                entries=[joined] if joined else [],
                provenance=provenance + [f"tables={tables}"],
                context_budget_chars=budget,
            )
        return self._lookup_live(
            tables,
            budget=budget,
            allow_stale_on_429=allow_stale_on_429,
            version_tag=version_tag or "default",
            force_refresh=force_refresh,
        )

    def _access_token(self) -> str:
        if not self.runtime_sa:
            raise RuntimeError(
                "CONTEXTGUARD_RUNTIME_SA is required for live LookupContext. "
                "Administrative ADC must not be used as a runtime fallback."
            )
        cmd = [
            "gcloud",
            "auth",
            "print-access-token",
            f"--impersonate-service-account={self.runtime_sa}",
        ]
        return subprocess.check_output(
            cmd,
            text=True,
            stderr=subprocess.PIPE,
            timeout=30,
        ).strip()

    def _resource_path(self, table_spec: str) -> str:
        cleaned = table_spec.strip().strip("`")
        if cleaned.startswith("projects/") and "/entries/" in cleaned:
            return cleaned
        parts = cleaned.split(".")
        if len(parts) == 2:
            project, dataset, table = self.project_id, parts[0], parts[1]
        elif len(parts) == 3:
            project, dataset, table = parts
        else:
            raise ValueError(f"invalid table/entry ref: {table_spec}")
        assert project
        return (
            f"projects/{project}/locations/{self.location}/entryGroups/@bigquery/entries/"
            f"bigquery.googleapis.com/projects/{project}/datasets/{dataset}/tables/{table}"
        )

    def _lookup_live(
        self,
        resources: list[str],
        *,
        budget: int,
        allow_stale_on_429: bool,
        version_tag: str,
        force_refresh: bool = False,
    ) -> RetrievedContext:
        if not self.project_id:
            raise RuntimeError("project_id required for live LookupContext")

        key = self._cache_key(resources, version_tag=version_tag)
        if not force_refresh:
            cached = self.cache.get(key)
            if cached is not None:
                return cached

        deadline = time.monotonic() + self.overall_deadline_seconds
        last_err: Exception | None = None
        for attempt in range(self.max_retries + 1):
            if time.monotonic() > deadline:
                break
            try:
                ctx = self._lookup_live_once(resources, budget=budget)
                digest = hashlib.sha256("\n".join(ctx.entries).encode()).hexdigest()[:16]
                ctx.provenance.append(f"digest={digest}")
                self.cache.put(key, ctx)
                self.cache.put(self._cache_key(resources, version_tag=digest), ctx)
                return ctx
            except RuntimeError as exc:
                last_err = exc
                if "HTTP 429" not in str(exc):
                    raise
                retry_after = 0.05 * (2**attempt) + random.uniform(0, 0.02)
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                time.sleep(min(retry_after, max(0.0, remaining)))

        if allow_stale_on_429:
            stale = self.cache.get(key)
            if stale is not None:
                stale.provenance.append("cache=stale_ok_after_429")
                return stale
        raise RuntimeError(str(last_err) if last_err else "LookupContext failed after retries")

    def _lookup_live_once(self, resources: list[str], *, budget: int) -> RetrievedContext:
        token = self._access_token()
        url = (
            f"https://dataplex.googleapis.com/v1/projects/{self.project_id}/"
            f"locations/{self.location}:lookupContext"
        )
        payload = {
            "resources": [self._resource_path(r) for r in resources],
            "options": {"format": "yaml", "context_budget": str(budget)},
        }
        req = request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            method="POST",
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/json",
                "Content-Type": "application/json",
                "x-goog-user-project": self.project_id,
            },
        )
        try:
            with request.urlopen(req, timeout=30) as resp:
                body = json.loads(resp.read().decode("utf-8"))
        except error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"LookupContext HTTP {exc.code}: {detail}") from exc

        ctx_text = body.get("context") or ""
        return RetrievedContext(
            mode="live",
            project_id=self.project_id,
            location=self.location,
            entries=[ctx_text] if ctx_text else [],
            provenance=[
                "mode=live",
                f"identity={self.runtime_sa}",
                f"resources={resources}",
                "retrieved_via=LookupContext",
                "cache=miss",
            ],
            context_budget_chars=budget,
        )

    def invalidate_cache(self) -> None:
        self.cache.invalidate()
