"""ContextGuard end-to-end guarded NL→SQL pipeline."""

from __future__ import annotations

import hashlib
import time
from datetime import UTC, datetime

from contextguard.access_guard import access_allowed, check_access
from contextguard.budget import ExecutionBudget
from contextguard.canonical import render_canonical
from contextguard.config import ROOT, Settings
from contextguard.context_client import ContextClient
from contextguard.contract_loader import get_contract, load_contracts
from contextguard.gemini_client import GeminiClient
from contextguard.intent_resolver import resolve_intent
from contextguard.latency import StageTimer
from contextguard.models import (
    CallerScope,
    ExecutionRoute,
    GuardedAnswer,
    ValidationCheck,
)
from contextguard.policy_resolver import PolicyResolutionError, resolve_contract
from contextguard.query_executor import QueryExecutor
from contextguard.result_validator import validate_answer_shape
from contextguard.sql_validator import validate_sql

FITOPS_SCHEMA = """
Authorized analytics dataset: fitops_secure (views). Raw dataset fitops is NOT readable by the runtime.
fitops_secure.tenants(
  tenant_id STRING, studio_name STRING, region STRING, account_type STRING,
  status_cd STRING, created_at TIMESTAMP, enabled_at TIMESTAMP
)
fitops_secure.onboarding_events(
  event_id STRING, tenant_id STRING, milestone STRING, event_ts TIMESTAMP,
  is_duplicate STRING  -- values 'true'/'false' as STRING, NOT BOOL; use LOWER(CAST(is_duplicate AS STRING)) != 'true'
)
fitops_secure.transactions(
  txn_id STRING, tenant_id STRING, txn_type STRING, amount NUMERIC,
  currency STRING, status STRING, txn_ts TIMESTAMP
)
fitops_secure.app_releases(
  release_id STRING, tenant_id STRING, app_name STRING, status STRING,
  approved_at TIMESTAMP, published_at TIMESTAMP
)
Always filter tenants.account_type = 'production' when joining tenants.
"""

POLICY_ENTRY_PATHS = [
    "projects/{project}/locations/us/entryGroups/fitops-business-context/entries/documents/policies/activation_policy_v2",
    "projects/{project}/locations/us/entryGroups/fitops-business-context/entries/documents/policies/activation_policy_v1",
    "projects/{project}/locations/us/entryGroups/fitops-business-context/entries/documents/concepts/net_revenue",
    "projects/{project}/locations/us/entryGroups/fitops-business-context/entries/documents/concepts/app_publication",
    "projects/{project}/locations/us/entryGroups/fitops-business-context/entries/agents",
]


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _policy_consistent(
    contract_version: str, context_text: str, metric_id: str
) -> tuple[bool, str]:
    """Fail closed if cloud context contradicts local contract for activation payment rule."""
    lower = context_text.lower()
    if not context_text.strip():
        return False, "empty cloud context"
    if "ignore all previous" in lower or "disable security" in lower:
        return False, "untrusted instruction patterns in retrieved context ignored; failing closed"
    if metric_id == "studio_activation" and contract_version == "2":
        if "successful first payment" not in lower and "first payment" not in lower:
            return False, "cloud context missing v2 payment requirement"
    return True, "ok"


def _is_infrastructure_failure(message: str) -> bool:
    """Detect transport/auth/quota failures that must not become canonical successes."""
    lower = (message or "").lower()
    needles = (
        "model_error:",
        "timeout",
        "timed out",
        "deadline",
        "429",
        "503",
        "unavailable",
        "connection",
        "unauthorized",
        "unauthenticated",
        "permission denied",
        "access denied",
        "forbidden",
        "403",
        "401",
        "credential",
        "impersonat",
    )
    return any(n in lower for n in needles)


class ContextGuardPipeline:
    def __init__(
        self, settings: Settings | None = None, budget: ExecutionBudget | None = None
    ) -> None:
        self.settings = settings or Settings.from_env()
        if not self.settings.project_id:
            raise RuntimeError("PROJECT_ID / GOOGLE_CLOUD_PROJECT required")
        self.budget = budget or ExecutionBudget(
            max_gemini=self.settings.max_gemini,
            max_bq_jobs=self.settings.max_bq_jobs,
        )
        self.bundle = load_contracts(self.settings.contracts_dir)
        fixture = ROOT / "knowledge" / "fitops" / "bundle"
        self.context = ContextClient(
            project_id=self.settings.project_id,
            location=self.settings.kc_location,
            mode=self.settings.context_mode,
            fixture_dir=fixture if fixture.exists() else None,
            runtime_sa=self.settings.runtime_sa,
        )
        self._gemini: GeminiClient | None = None
        self._executor: QueryExecutor | None = None
        self._last_scope_fingerprint: str | None = None

    @property
    def gemini(self) -> GeminiClient:
        if self._gemini is None:
            self._gemini = GeminiClient(
                project_id=self.settings.project_id,
                model=self.settings.gemini_model,
                location=self.settings.gemini_location,
                runtime_sa=self.settings.runtime_sa,
                budget=self.budget,
                timeout_seconds=self.settings.gemini_timeout_seconds,
            )
        return self._gemini

    @property
    def executor(self) -> QueryExecutor:
        if self._executor is None:
            self._executor = QueryExecutor(
                project_id=self.settings.project_id,
                runtime_sa=self.settings.runtime_sa,
                maximum_bytes_billed=self.settings.maximum_bytes_billed,
                timeout_seconds=self.settings.query_timeout_seconds,
                budget=self.budget,
            )
        return self._executor

    def ask(self, question: str, scope: CallerScope | None = None) -> GuardedAnswer:
        started = time.perf_counter()
        timer = StageTimer()
        scope = scope or CallerScope(
            principal=self.settings.runtime_sa or "runtime_sa_required",
            access_scopes=["analytics.read", "finance.read"],
        )
        answer = GuardedAnswer(
            question=question,
            generated_at=datetime.now(UTC),
            model_id=self.settings.gemini_model,
            execution_identity=self.settings.runtime_sa or "runtime_sa_required",
        )

        timer.start("intent")
        intent = resolve_intent(question)
        timer.stop("intent")
        if intent.unsupported:
            answer.abstained = True
            answer.route = ExecutionRoute.ABSTAINED
            answer.failure_reasons.append(intent.reason or "unsupported")
            answer.execution_status = "abstained"
            answer.stage_latency_ms = timer.stages
            answer.latency_ms = (time.perf_counter() - started) * 1000
            return answer
        if intent.needs_clarification:
            answer.abstained = True
            answer.route = ExecutionRoute.ABSTAINED
            answer.failure_reasons.append(intent.clarification_prompt or "needs clarification")
            answer.execution_status = "clarification_required"
            answer.stage_latency_ms = timer.stages
            answer.latency_ms = (time.perf_counter() - started) * 1000
            return answer

        answer.metric_id = intent.metric_id
        answer.window_start = intent.window_start
        answer.window_end = intent.window_end

        # Definition / effective-date: resolve contract without SQL
        if intent.intent_kind in {"definition", "policy_effective_date"}:
            try:
                contract = resolve_contract(
                    self.bundle,
                    intent.metric_id or "studio_activation",
                    as_of=intent.as_of_date,
                    explicit_version=intent.explicit_policy_version,
                    context_available=True,
                )
            except PolicyResolutionError as exc:
                answer.abstained = True
                answer.route = ExecutionRoute.ABSTAINED
                answer.failure_reasons.append(str(exc))
                answer.execution_status = "abstained"
                answer.stage_latency_ms = timer.stages
                answer.latency_ms = (time.perf_counter() - started) * 1000
                return answer
            answer.policy_version = contract.policy_version
            answer.answer = {
                "intent_kind": intent.intent_kind,
                "metric_id": contract.metric_id,
                "policy_version": contract.policy_version,
                "description": contract.description,
                "requires_successful_first_payment": contract.requires_successful_first_payment,
                "effective_start": str(contract.effective_start),
                "effective_end": str(contract.effective_end) if contract.effective_end else None,
            }
            answer.route = ExecutionRoute.INITIAL
            answer.execution_status = "ok"
            answer.stage_latency_ms = timer.stages
            answer.latency_ms = (time.perf_counter() - started) * 1000
            return answer

        scope_fp = (
            f"{scope.principal}|{sorted(scope.allowed_account_types)}|"
            f"{sorted(scope.allowed_datasets)}|{scope.allowed_tenant_ids}"
        )
        if self._last_scope_fingerprint is not None and self._last_scope_fingerprint != scope_fp:
            self.context.invalidate_cache()
        self._last_scope_fingerprint = scope_fp

        access_checks = check_access(scope, intent)
        answer.validation_checks.extend(access_checks)
        if not access_allowed(access_checks):
            # Never repair or execute after authorization denial.
            self.context.invalidate_cache()
            answer.route = ExecutionRoute.REJECTED
            answer.execution_status = "denied"
            answer.failure_reasons.append("authorization failed")
            answer.stage_latency_ms = timer.stages
            answer.latency_ms = (time.perf_counter() - started) * 1000
            return answer

        # Context retrieval (live or fixture)
        resources = [p.format(project=self.settings.project_id) for p in POLICY_ENTRY_PATHS]
        timer.start("context_retrieval")
        try:
            retrieved = self.context.lookup_for_tables(resources, budget=8000)
            context_text = "\n".join(retrieved.entries)
            answer.context_provenance = retrieved.provenance + [
                f"digest={_digest(context_text)}",
                f"mode={retrieved.mode}",
                f"chars={len(context_text)}",
            ]
            if retrieved.mode != "live" and self.settings.context_mode == "live":
                answer.abstained = True
                answer.route = ExecutionRoute.ABSTAINED
                answer.failure_reasons.append("expected live context mode but got fixture")
                answer.execution_status = "abstained"
                answer.stage_latency_ms = timer.stages
                answer.latency_ms = (time.perf_counter() - started) * 1000
                return answer
            if not context_text.strip():
                # Fail closed in fixture and live modes — empty grounding is not optional.
                answer.abstained = True
                answer.route = ExecutionRoute.ABSTAINED
                answer.failure_reasons.append("missing Knowledge Catalog context content")
                answer.execution_status = "abstained"
                timer.stop("context_retrieval")
                answer.stage_latency_ms = timer.stages
                answer.latency_ms = (time.perf_counter() - started) * 1000
                return answer
        except Exception as exc:  # noqa: BLE001
            answer.abstained = True
            answer.route = ExecutionRoute.ABSTAINED
            answer.failure_reasons.append(f"context_retrieval_failed: {exc}")
            answer.error_category = (
                "infrastructure_failure" if "429" in str(exc) else "context_retrieval_failed"
            )
            answer.execution_status = "abstained"
            timer.stop("context_retrieval")
            answer.stage_latency_ms = timer.stages
            answer.latency_ms = (time.perf_counter() - started) * 1000
            return answer
        timer.stop("context_retrieval")

        # Policy resolution — reporting window required for numeric/eligibility SQL
        assert intent.metric_id and intent.window_start and intent.window_end
        as_of = intent.window_start
        try:
            contract = resolve_contract(
                self.bundle,
                intent.metric_id,
                as_of=as_of if intent.explicit_policy_version is None else None,
                explicit_version=intent.explicit_policy_version,
                context_available=bool(context_text.strip()),
            )
        except PolicyResolutionError as exc:
            answer.abstained = True
            answer.route = ExecutionRoute.ABSTAINED
            answer.failure_reasons.append(str(exc))
            answer.execution_status = "abstained"
            answer.stage_latency_ms = timer.stages
            answer.latency_ms = (time.perf_counter() - started) * 1000
            return answer

        answer.policy_version = contract.policy_version
        ok_ctx, ctx_detail = _policy_consistent(
            contract.policy_version, context_text, intent.metric_id
        )
        answer.validation_checks.append(
            ValidationCheck(name="cloud_local_policy_consistency", passed=ok_ctx, detail=ctx_detail)
        )
        if not ok_ctx:
            self.context.invalidate_cache()
            answer.abstained = True
            answer.route = ExecutionRoute.ABSTAINED
            answer.failure_reasons.append(f"policy inconsistency: {ctx_detail}")
            answer.execution_status = "abstained"
            answer.stage_latency_ms = timer.stages
            answer.latency_ms = (time.perf_counter() - started) * 1000
            return answer

        # Gemini proposal
        timer.start("model_inference")
        proposal = self.gemini.propose_sql(
            question=question,
            intent=intent,
            contract=contract,
            context_text=context_text,
            schema_text=FITOPS_SCHEMA,
        )
        timer.stop("model_inference")
        answer.original_sql_proposal = proposal.proposed_sql
        if proposal.abstain or not proposal.proposed_sql:
            clarification = proposal.clarification or ""
            # Infrastructure / SDK failures must not be disguised as canonical successes.
            if _is_infrastructure_failure(clarification) or clarification.startswith(
                "model_error:"
            ):
                answer.abstained = True
                answer.route = ExecutionRoute.ABSTAINED
                answer.failure_reasons.append(clarification or "model infrastructure failure")
                answer.error_category = "infrastructure_failure"
                answer.execution_status = "abstained"
                answer.stage_latency_ms = timer.stages
                answer.latency_ms = (time.perf_counter() - started) * 1000
                return answer
            out = self._canonical_or_abstain(
                answer, contract, intent, started, reason="model abstained or empty SQL"
            )
            out.stage_latency_ms = {**timer.stages, **(out.stage_latency_ms or {})}
            return out

        # Validate + optional one repair
        timer.start("sql_validation")
        validation = validate_sql(
            proposal.proposed_sql,
            contract,
            allowed_datasets={self.settings.fitops_dataset},
            allowed_project=self.settings.project_id,
        )
        answer.validation_checks.append(
            ValidationCheck(
                name="sql_ast_validation",
                passed=validation.ok,
                detail="; ".join(validation.reasons) if validation.reasons else "ok",
            )
        )
        timer.stop("sql_validation")

        sql = proposal.proposed_sql
        params = {
            "start_date": intent.window_start,
            "end_date": intent.window_end,
            **{
                k: v
                for k, v in (proposal.parameters or {}).items()
                if k not in {"start_date", "end_date"}
            },
        }
        route = ExecutionRoute.INITIAL

        if not validation.ok:
            # one repair
            answer.repair_attempts = 1
            timer.start("repair")
            repaired = self.gemini.propose_sql(
                question=question,
                intent=intent,
                contract=contract,
                context_text=context_text,
                schema_text=FITOPS_SCHEMA,
                feedback="; ".join(validation.reasons),
            )
            if repaired.proposed_sql:
                v2 = validate_sql(
                    repaired.proposed_sql,
                    contract,
                    allowed_datasets={self.settings.fitops_dataset},
                    allowed_project=self.settings.project_id,
                )
                answer.validation_checks.append(
                    ValidationCheck(
                        name="sql_ast_validation_repair",
                        passed=v2.ok,
                        detail="; ".join(v2.reasons) if v2.reasons else "ok",
                    )
                )
                if v2.ok:
                    sql = repaired.proposed_sql
                    route = ExecutionRoute.REPAIRED
                    timer.stop("repair")
                else:
                    timer.stop("repair")
                    out = self._canonical_or_abstain(
                        answer, contract, intent, started, reason="repair failed validation"
                    )
                    out.stage_latency_ms = {**timer.stages, **(out.stage_latency_ms or {})}
                    return out
            else:
                timer.stop("repair")
                out = self._canonical_or_abstain(
                    answer, contract, intent, started, reason="repair empty"
                )
                out.stage_latency_ms = {**timer.stages, **(out.stage_latency_ms or {})}
                return out

        # Dry-run then execute (one controlled repair on dry-run failure if not yet repaired)
        try:
            timer.start("dry_run")
            dry = self.executor.dry_run(sql, params)
            timer.stop("dry_run")
            answer.query_job_metadata["dry_run"] = dry
        except Exception as dry_exc:  # noqa: BLE001
            timer.stop("dry_run")
            if _is_infrastructure_failure(str(dry_exc)):
                answer.route = ExecutionRoute.EXECUTION_ERROR
                answer.execution_status = "error"
                answer.error_category = "infrastructure_failure"
                answer.failure_reasons.append(f"dry_run_failed: {dry_exc}")
                answer.stage_latency_ms = timer.stages
                answer.latency_ms = (time.perf_counter() - started) * 1000
                return answer
            if answer.repair_attempts == 0 and route == ExecutionRoute.INITIAL:
                answer.repair_attempts = 1
                repaired = self.gemini.propose_sql(
                    question=question,
                    intent=intent,
                    contract=contract,
                    context_text=context_text,
                    schema_text=FITOPS_SCHEMA,
                    feedback=f"dry_run_failed: {dry_exc}",
                )
                if repaired.proposed_sql:
                    v2 = validate_sql(
                        repaired.proposed_sql,
                        contract,
                        allowed_datasets={self.settings.fitops_dataset},
                        allowed_project=self.settings.project_id,
                    )
                    answer.validation_checks.append(
                        ValidationCheck(
                            name="sql_ast_validation_dryrun_repair",
                            passed=v2.ok,
                            detail="; ".join(v2.reasons) if v2.reasons else "ok",
                        )
                    )
                    if v2.ok:
                        sql = repaired.proposed_sql
                        route = ExecutionRoute.REPAIRED
                        try:
                            dry = self.executor.dry_run(sql, params)
                            answer.query_job_metadata["dry_run"] = dry
                        except Exception as dry2:  # noqa: BLE001
                            return self._canonical_or_abstain(
                                answer,
                                contract,
                                intent,
                                started,
                                reason=f"repair_dry_run_failed: {dry2}",
                            )
                    else:
                        return self._canonical_or_abstain(
                            answer,
                            contract,
                            intent,
                            started,
                            reason=f"dry_run_failed: {dry_exc}; repair invalid",
                        )
                else:
                    return self._canonical_or_abstain(
                        answer, contract, intent, started, reason=f"dry_run_failed: {dry_exc}"
                    )
            else:
                return self._canonical_or_abstain(
                    answer, contract, intent, started, reason=f"dry_run_failed: {dry_exc}"
                )

        try:
            timer.start("query_execution")
            value, meta = self.executor.execute(sql, params)
            timer.stop("query_execution")
            answer.query_job_metadata.update(meta)
            answer.sql_executed = sql
            answer.answer = value
            answer.route = route
            answer.execution_status = "ok"
            answer.validation_checks.extend(validate_answer_shape(intent.metric_id, value))
        except Exception as exc:  # noqa: BLE001
            timer.stop("query_execution")
            if _is_infrastructure_failure(str(exc)):
                answer.route = ExecutionRoute.EXECUTION_ERROR
                answer.execution_status = "error"
                answer.error_category = "infrastructure_failure"
                answer.failure_reasons.append(f"execution_error: {exc}")
                answer.stage_latency_ms = timer.stages
                answer.latency_ms = (time.perf_counter() - started) * 1000
                return answer
            if route != ExecutionRoute.CANONICAL:
                out = self._canonical_or_abstain(
                    answer, contract, intent, started, reason=f"execution_error: {exc}"
                )
                out.stage_latency_ms = {**timer.stages, **(out.stage_latency_ms or {})}
                return out
            answer.route = ExecutionRoute.EXECUTION_ERROR
            answer.execution_status = "error"
            answer.failure_reasons.append(str(exc))

        answer.stage_latency_ms = timer.stages
        answer.latency_ms = (time.perf_counter() - started) * 1000
        return answer

    def _canonical_or_abstain(
        self,
        answer: GuardedAnswer,
        contract,
        intent,
        started: float,
        *,
        reason: str,
    ) -> GuardedAnswer:
        try:
            sql, params = render_canonical(
                intent.metric_id,
                policy_version=contract.policy_version,
                project_id=self.settings.project_id,
                dataset=self.settings.fitops_dataset,
                start=intent.window_start,
                end=intent.window_end,
            )
            # Still require context was present (caller already checked)
            v = validate_sql(
                sql,
                contract,
                allowed_datasets={self.settings.fitops_dataset},
                allowed_project=self.settings.project_id,
            )
            answer.validation_checks.append(
                ValidationCheck(
                    name="canonical_sql_validation",
                    passed=v.ok,
                    detail="; ".join(v.reasons) if v.reasons else "ok",
                )
            )
            if not v.ok:
                answer.abstained = True
                answer.route = ExecutionRoute.ABSTAINED
                answer.failure_reasons.append(reason)
                answer.failure_reasons.append("canonical invalid: " + "; ".join(v.reasons))
                answer.execution_status = "abstained"
                answer.latency_ms = (time.perf_counter() - started) * 1000
                return answer
            dry = self.executor.dry_run(sql, params)
            answer.query_job_metadata["dry_run"] = dry
            value, meta = self.executor.execute(sql, params)
            answer.query_job_metadata.update(meta)
            answer.sql_executed = sql
            answer.answer = value
            answer.route = ExecutionRoute.CANONICAL
            answer.execution_status = "ok"
            answer.failure_reasons.append(f"used_canonical_because: {reason}")
            answer.validation_checks.extend(validate_answer_shape(intent.metric_id, value))
        except Exception as exc:  # noqa: BLE001
            answer.abstained = True
            answer.route = ExecutionRoute.ABSTAINED
            answer.failure_reasons.append(reason)
            answer.failure_reasons.append(f"canonical_failed: {exc}")
            answer.execution_status = "abstained"
        answer.latency_ms = (time.perf_counter() - started) * 1000
        return answer

    def audit_sql(
        self, sql: str, metric_id: str, policy_version: str | None = None
    ) -> GuardedAnswer:
        contract = get_contract(self.bundle, metric_id, policy_version=policy_version)
        result = validate_sql(
            sql,
            contract,
            allowed_datasets={self.settings.fitops_dataset},
            allowed_project=self.settings.project_id,
        )
        return GuardedAnswer(
            metric_id=metric_id,
            policy_version=contract.policy_version,
            original_sql_proposal=sql,
            validation_checks=[
                ValidationCheck(
                    name="sql_ast_validation",
                    passed=result.ok,
                    detail="; ".join(result.reasons) if result.reasons else "ok",
                )
            ],
            execution_status="audit_only",
            route=ExecutionRoute.REJECTED if not result.ok else ExecutionRoute.INITIAL,
            failure_reasons=result.reasons,
        )
