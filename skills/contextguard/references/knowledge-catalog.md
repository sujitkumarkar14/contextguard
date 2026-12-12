# Knowledge Catalog grounding

## Live retrieval

`ContextClient` calls Dataplex `LookupContext` under the **runtime SA** (impersonation required; no admin ADC fallback). Fixture mode reads local markdown under `knowledge/` and must be labeled `mode=fixture`.

## Cache (implemented)

Identity-scoped in-memory cache (`contextguard.context_cache.ContextCache`):

| Property | Value |
|----------|-------|
| Key | project, location, identity (`CONTEXTGUARD_RUNTIME_SA`), resources, context set, version tag |
| Default TTL | **300 seconds** |
| Hit provenance | `cache=hit`, `cache_age_s=…`, `cache_ttl_s=300` |
| HTTP 429 | Exponential backoff; if still failing and entry within TTL → reuse with `cache=stale_ok_after_429`; else raise → pipeline abstains as `infrastructure_failure` |
| Invalidation | Full clear on policy conflict; on **authorization denial**; when **caller scope fingerprint changes** between asks |

### IAM / freshness limitation

A cache hit proves only that LookupContext text was retrieved earlier under that identity/resource key. **IAM revocation or ACL changes may not be visible until TTL expiry or explicit invalidation.** Do not treat cached context as a live authorization proof. Re-probe under the runtime SA when access decisions matter.

## Policy entries

Prefer Context Set **entry** resource paths for policy prose. Table entries often return schema only.

If retrieved text is empty, truncated such that required policy rules are missing, or contradicts local contracts → fail closed / abstain (incomplete grounding). Never invent missing policy text.
