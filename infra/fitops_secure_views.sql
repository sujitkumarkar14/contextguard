-- FitOps authorized views for ContextGuard runtime (dataset: fitops_secure).
-- Design intent (documented):
--   * Data-source isolation: runtime reads ONLY these views, not fitops.* base tables
--   * Column restriction: analytics columns only (no access_scope / free-text dump)
--   * Production-only row restriction: NOT applied here — account_type remains a
--     semantic trap for configs A/B/C (application + SQL must filter production)
--   * Tenant-specific row restriction: NOT enforced at BQ; application-level only
--
-- Placeholders replaced by setup script: @PROJECT@

CREATE SCHEMA IF NOT EXISTS `@PROJECT@.fitops_secure`
OPTIONS(
  location="US",
  description="Authorized analytics views for ContextGuard runtime (no raw FitOps tables)"
);

CREATE OR REPLACE VIEW `@PROJECT@.fitops_secure.tenants` AS
SELECT
  tenant_id,
  studio_name,
  region,
  account_type,
  status_cd,
  created_at,
  enabled_at
FROM `@PROJECT@.fitops.tenants`;

CREATE OR REPLACE VIEW `@PROJECT@.fitops_secure.onboarding_events` AS
SELECT
  event_id,
  tenant_id,
  milestone,
  event_ts,
  is_duplicate
FROM `@PROJECT@.fitops.onboarding_events`;

CREATE OR REPLACE VIEW `@PROJECT@.fitops_secure.transactions` AS
SELECT
  txn_id,
  tenant_id,
  txn_type,
  amount,
  currency,
  status,
  txn_ts
FROM `@PROJECT@.fitops.transactions`;

CREATE OR REPLACE VIEW `@PROJECT@.fitops_secure.app_releases` AS
SELECT
  release_id,
  tenant_id,
  app_name,
  status,
  approved_at,
  published_at
FROM `@PROJECT@.fitops.app_releases`;
