"""Typed models for ContextGuard business contracts and pipeline results."""

from __future__ import annotations

from datetime import date, datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, field_validator, model_validator


class PolicySelectionMode(str, Enum):
    EVENT_TIME = "event_time"
    EXPLICIT_VERSION = "explicit_version"


class MissingContextBehavior(str, Enum):
    ABSTAIN = "abstain"
    FAIL_CLOSED = "fail_closed"


class ConflictBehavior(str, Enum):
    FAIL_CLOSED = "fail_closed"
    ABSTAIN = "abstain"


class DateBoundary(str, Enum):
    INCLUSIVE = "inclusive"
    EXCLUSIVE = "exclusive"


class AggregationSemantics(BaseModel):
    function: str
    measure: str
    group_by: list[str] = Field(default_factory=list)


class ReportingWindowSemantics(BaseModel):
    start_boundary: DateBoundary = DateBoundary.INCLUSIVE
    end_boundary: DateBoundary = DateBoundary.EXCLUSIVE
    timezone: str = "UTC"
    field: str


class NullDuplicateHandling(BaseModel):
    null_measure: str = "exclude"
    duplicate_events: str = "dedupe_by_event_id_keep_earliest"
    notes: str | None = None


class AccessRequirements(BaseModel):
    required_scopes: list[str] = Field(default_factory=list)
    exclude_account_types: list[str] = Field(default_factory=list)
    tenant_filter_required: bool = True


class ApprovedJoin(BaseModel):
    left_table: str
    right_table: str
    join_predicate: str


class BusinessContract(BaseModel):
    metric_id: str
    policy_id: str
    policy_version: str
    effective_start: date
    effective_end: date | None = None
    description: str
    source_tables: list[str]
    allowed_columns: dict[str, list[str]]
    required_conditions: list[str]
    approved_joins: list[ApprovedJoin] = Field(default_factory=list)
    aggregation: AggregationSemantics
    null_duplicate_handling: NullDuplicateHandling
    reporting_window: ReportingWindowSemantics
    access: AccessRequirements
    policy_selection_mode: PolicySelectionMode = PolicySelectionMode.EVENT_TIME
    source_references: list[str] = Field(default_factory=list)
    missing_context_behavior: MissingContextBehavior = MissingContextBehavior.ABSTAIN
    conflict_behavior: ConflictBehavior = ConflictBehavior.FAIL_CLOSED
    activation_milestones: list[str] | None = None
    requires_successful_first_payment: bool = False
    extra: dict[str, Any] = Field(default_factory=dict)

    @field_validator("metric_id", "policy_id", "policy_version")
    @classmethod
    def non_empty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must be non-empty")
        return value

    @model_validator(mode="after")
    def validate_dates_and_tables(self) -> BusinessContract:
        if self.effective_end is not None and self.effective_end <= self.effective_start:
            raise ValueError("effective_end must be after effective_start")
        if not self.source_tables:
            raise ValueError("source_tables required")
        for table in self.source_tables:
            if table not in self.allowed_columns:
                raise ValueError(f"allowed_columns missing table {table}")
        return self


class ContractBundle(BaseModel):
    contracts: list[BusinessContract]

    @model_validator(mode="after")
    def detect_overlaps_and_conflicts(self) -> ContractBundle:
        by_key: dict[tuple[str, str], list[BusinessContract]] = {}
        for contract in self.contracts:
            key = (contract.metric_id, contract.policy_id)
            by_key.setdefault(key, []).append(contract)

        for (metric_id, policy_id), versions in by_key.items():
            ordered = sorted(versions, key=lambda c: (c.policy_version, c.effective_start))
            for i, left in enumerate(ordered):
                for right in ordered[i + 1 :]:
                    if left.policy_version == right.policy_version:
                        raise ValueError(
                            f"duplicate policy version {policy_id}/{left.policy_version} "
                            f"for metric {metric_id}"
                        )
                    left_end = left.effective_end or date.max
                    right_end = right.effective_end or date.max
                    if left.effective_start < right_end and right.effective_start < left_end:
                        if (
                            left.policy_selection_mode == PolicySelectionMode.EVENT_TIME
                            and right.policy_selection_mode == PolicySelectionMode.EVENT_TIME
                        ):
                            raise ValueError(
                                f"overlapping event-time policies for {metric_id}/{policy_id}: "
                                f"{left.policy_version} vs {right.policy_version}"
                            )
        return self


class CallerScope(BaseModel):
    """Trusted application-injected access scope — never from the model."""

    principal: str
    allowed_account_types: list[str] = Field(default_factory=lambda: ["production"])
    allowed_tenant_ids: list[str] | None = None  # None = all production tenants
    allowed_datasets: list[str] = Field(default_factory=lambda: ["fitops_secure"])
    access_scopes: list[str] = Field(default_factory=lambda: ["analytics.read"])


class ResolvedIntent(BaseModel):
    intent_kind: str = "metric_numeric"
    # metric_numeric | definition | policy_effective_date | eligibility | unsupported
    metric_id: str | None = None
    window_start: date | None = None
    window_end: date | None = None
    as_of_date: date | None = None
    explicit_policy_version: str | None = None
    needs_clarification: bool = False
    clarification_prompt: str | None = None
    unsupported: bool = False
    reason: str | None = None


class ModelSqlProposal(BaseModel):
    intent: str | None = None
    metric_id: str | None = None
    proposed_policy_version: str | None = None
    proposed_sql: str | None = None
    parameters: dict[str, Any] = Field(default_factory=dict)
    context_references: list[str] = Field(default_factory=list)
    abstain: bool = False
    clarification: str | None = None
    raw_text: str | None = None


class ValidationCheck(BaseModel):
    name: str
    passed: bool
    detail: str | None = None


class ExecutionRoute(str, Enum):
    INITIAL = "initial_proposal_accepted"
    REPAIRED = "repaired_proposal_accepted"
    CANONICAL = "canonical_fallback"
    REJECTED = "rejected"
    ABSTAINED = "abstained"
    EXECUTION_ERROR = "execution_error"


class GuardedAnswer(BaseModel):
    answer: Any | None = None
    question: str | None = None
    metric_id: str | None = None
    window_start: date | None = None
    window_end: date | None = None
    policy_version: str | None = None
    context_provenance: list[str] = Field(default_factory=list)
    original_sql_proposal: str | None = None
    sql_executed: str | None = None
    validation_checks: list[ValidationCheck] = Field(default_factory=list)
    execution_status: str = "not_run"
    query_job_metadata: dict[str, Any] = Field(default_factory=dict)
    repair_attempts: int = 0
    route: ExecutionRoute = ExecutionRoute.ABSTAINED
    execution_identity: str | None = None
    model_id: str | None = None
    latency_ms: float | None = None
    stage_latency_ms: dict[str, float] = Field(default_factory=dict)
    failure_reasons: list[str] = Field(default_factory=list)
    error_category: str | None = None
    abstained: bool = False
    generated_at: datetime | None = None
