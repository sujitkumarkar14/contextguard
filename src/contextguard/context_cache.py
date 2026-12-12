"""Identity-scoped Knowledge Catalog context cache (no credentials stored)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any


@dataclass(frozen=True)
class CacheKey:
    project_id: str
    location: str
    identity: str
    resources: tuple[str, ...]
    context_set: str
    version_tag: str


class ContextCache:
    """In-memory cache of RetrievedContext objects (typed loosely to avoid import cycles)."""

    def __init__(self, *, ttl_seconds: int = 300) -> None:
        self.ttl_seconds = ttl_seconds
        self._store: dict[CacheKey, tuple[Any, datetime]] = {}

    def get(self, key: CacheKey) -> Any | None:
        item = self._store.get(key)
        if not item:
            return None
        ctx, stored_at = item
        age = datetime.now(UTC) - stored_at
        if age > timedelta(seconds=self.ttl_seconds):
            del self._store[key]
            return None
        # Mutate provenance copy on a shallow clone of dataclass-like object
        from contextguard.context_client import RetrievedContext

        return RetrievedContext(
            mode=ctx.mode,
            project_id=ctx.project_id,
            location=ctx.location,
            entries=list(ctx.entries),
            provenance=list(ctx.provenance)
            + [
                "cache=hit",
                f"cache_age_s={int(age.total_seconds())}",
                f"cache_ttl_s={self.ttl_seconds}",
            ],
            retrieved_at=ctx.retrieved_at,
            context_budget_chars=ctx.context_budget_chars,
        )

    def put(self, key: CacheKey, ctx: Any) -> None:
        self._store[key] = (ctx, datetime.now(UTC))

    def invalidate(self, key: CacheKey | None = None) -> None:
        if key is None:
            self._store.clear()
        else:
            self._store.pop(key, None)
