"""Knowledge Catalog cache and 429 handling tests."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock, patch

import pytest

from contextguard.context_cache import CacheKey, ContextCache
from contextguard.context_client import ContextClient, RetrievedContext


def test_cache_hit_and_miss() -> None:
    cache = ContextCache(ttl_seconds=60)
    key = CacheKey(
        project_id="p",
        location="us",
        identity="sa@x",
        resources=("r1",),
        context_set="fitops-business-context",
        version_tag="v1",
    )
    assert cache.get(key) is None
    ctx = RetrievedContext(mode="live", project_id="p", location="us", entries=["hello"])
    cache.put(key, ctx)
    hit = cache.get(key)
    assert hit is not None
    assert hit.entries == ["hello"]
    assert any("cache=hit" in p for p in hit.provenance)


def test_cache_expired() -> None:
    cache = ContextCache(ttl_seconds=1)
    key = CacheKey("p", "us", "sa", ("r1",), "cs", "v1")
    ctx = RetrievedContext(mode="live", project_id="p", location="us", entries=["x"])
    cache.put(key, ctx)
    # force expiry
    cache._store[key] = (ctx, datetime.now(UTC) - timedelta(seconds=10))
    assert cache.get(key) is None


def test_cache_identity_isolation() -> None:
    cache = ContextCache(ttl_seconds=60)
    a = CacheKey("p", "us", "sa-a", ("r1",), "cs", "v1")
    b = CacheKey("p", "us", "sa-b", ("r1",), "cs", "v1")
    cache.put(a, RetrievedContext(mode="live", project_id="p", location="us", entries=["a"]))
    assert cache.get(b) is None
    assert cache.get(a) is not None


def test_cache_resource_scope_change() -> None:
    cache = ContextCache(ttl_seconds=60)
    a = CacheKey("p", "us", "sa", ("r1",), "cs", "v1")
    b = CacheKey("p", "us", "sa", ("r1", "r2"), "cs", "v1")
    cache.put(a, RetrievedContext(mode="live", project_id="p", location="us", entries=["a"]))
    assert cache.get(b) is None


def test_invalidate_on_conflict() -> None:
    cache = ContextCache(ttl_seconds=60)
    key = CacheKey("p", "us", "sa", ("r1",), "cs", "v1")
    cache.put(key, RetrievedContext(mode="live", project_id="p", location="us", entries=["a"]))
    cache.invalidate(key)
    assert cache.get(key) is None


def test_429_retries_then_uses_fresh_cache() -> None:
    cache = ContextCache(ttl_seconds=300)
    key_resources = [
        "projects/p/locations/us/entryGroups/fitops-business-context/entries/documents/policies/activation_policy_v2"
    ]
    client = ContextClient(
        project_id="p",
        location="us",
        mode="live",
        runtime_sa="sa@x",
        cache=cache,
        max_retries=1,
        overall_deadline_seconds=2.0,
    )
    cache.put(
        client._cache_key(key_resources, version_tag="default"),
        RetrievedContext(
            mode="live", project_id="p", location="us", entries=["cached policy first payment"]
        ),
    )
    with (
        patch.object(client, "_access_token", return_value="tok"),
        patch("contextguard.context_client.request.urlopen") as urlopen,
    ):
        fp = MagicMock()
        fp.read.return_value = b'{"error":{"code":429,"message":"Too many"}}'
        http_err = __import__("urllib.error").error.HTTPError(
            url="http://x", code=429, msg="Too many", hdrs={}, fp=fp
        )
        urlopen.side_effect = http_err
        out = client.lookup_for_tables(
            key_resources, budget=1000, allow_stale_on_429=True, force_refresh=True
        )
        assert "cached policy" in out.entries[0]
        assert any("cache=stale_ok_after_429" in p or "cache=hit" in p for p in out.provenance)


def test_429_without_cache_raises() -> None:
    client = ContextClient(
        project_id="p",
        location="us",
        mode="live",
        runtime_sa="sa@x",
        max_retries=0,
        overall_deadline_seconds=1.0,
    )
    with (
        patch.object(client, "_access_token", return_value="tok"),
        patch("contextguard.context_client.request.urlopen") as urlopen,
    ):
        fp = MagicMock()
        fp.read.return_value = b'{"error":{"code":429}}'
        http_err = __import__("urllib.error").error.HTTPError(
            url="http://x", code=429, msg="Too many", hdrs={}, fp=fp
        )
        urlopen.side_effect = http_err
        with pytest.raises(RuntimeError, match="429"):
            client.lookup_for_tables(
                ["projects/p/locations/us/entryGroups/x/entries/y"], budget=100
            )
