"""Resolve applicable business contract versions by event-time or explicit version."""

from __future__ import annotations

from datetime import date

from contextguard.models import (
    BusinessContract,
    ConflictBehavior,
    ContractBundle,
    MissingContextBehavior,
    PolicySelectionMode,
)


class PolicyResolutionError(Exception):
    """Raised when policy resolution must fail closed or abstain."""

    def __init__(self, message: str, *, abstain: bool = False) -> None:
        super().__init__(message)
        self.abstain = abstain


def resolve_contract(
    bundle: ContractBundle,
    metric_id: str,
    *,
    as_of: date | None = None,
    explicit_version: str | None = None,
    context_available: bool = True,
) -> BusinessContract:
    """Select a contract for a metric.

    - explicit_version: honor requested version regardless of as_of (labeled audit path).
    - otherwise: event-time selection using as_of (default today).
    """
    candidates = [c for c in bundle.contracts if c.metric_id == metric_id]
    if not candidates:
        raise PolicyResolutionError(f"no contracts for metric {metric_id}", abstain=True)

    sample = candidates[0]
    if not context_available:
        behavior = sample.missing_context_behavior
        if behavior in {MissingContextBehavior.ABSTAIN, MissingContextBehavior.FAIL_CLOSED}:
            raise PolicyResolutionError(
                f"missing Knowledge Catalog context for metric {metric_id}",
                abstain=behavior == MissingContextBehavior.ABSTAIN,
            )

    if explicit_version is not None:
        matches = [c for c in candidates if c.policy_version == explicit_version]
        if not matches:
            raise PolicyResolutionError(
                f"explicit policy version {explicit_version} not found for {metric_id}",
                abstain=True,
            )
        return matches[0]

    as_of = as_of or date.today()
    applicable: list[BusinessContract] = []
    for contract in candidates:
        # Event-time contracts use effective windows; explicit-only versions still
        # participate when their window contains as_of.
        end = contract.effective_end or date.max
        if contract.effective_start <= as_of < end:
            applicable.append(contract)

    if not applicable:
        raise PolicyResolutionError(
            f"no applicable contract for {metric_id} as_of {as_of}",
            abstain=True,
        )
    if len(applicable) > 1:
        if sample.conflict_behavior == ConflictBehavior.FAIL_CLOSED:
            raise PolicyResolutionError(
                f"conflicting contracts for {metric_id} as_of {as_of}: "
                f"{[c.policy_version for c in applicable]}",
                abstain=False,
            )
        raise PolicyResolutionError(
            f"conflicting contracts for {metric_id}; abstaining",
            abstain=True,
        )

    chosen = applicable[0]
    if (
        chosen.policy_selection_mode == PolicySelectionMode.EXPLICIT_VERSION
        and explicit_version is None
    ):
        raise PolicyResolutionError(
            f"metric {metric_id} requires explicit policy version",
            abstain=True,
        )
    return chosen
