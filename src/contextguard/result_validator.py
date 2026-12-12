"""Light post-execution shape checks (not golden answer lookup)."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

from contextguard.models import ValidationCheck


def validate_answer_shape(metric_id: str, answer: Any) -> list[ValidationCheck]:
    checks: list[ValidationCheck] = []
    if answer is None:
        checks.append(ValidationCheck(name="answer_present", passed=False, detail="null answer"))
        return checks
    checks.append(ValidationCheck(name="answer_present", passed=True))

    if metric_id in {"studio_activation", "app_publication"}:
        try:
            n = int(answer)
            checks.append(
                ValidationCheck(
                    name="answer_non_negative_int",
                    passed=n >= 0,
                    detail=str(n),
                )
            )
        except (TypeError, ValueError):
            checks.append(
                ValidationCheck(
                    name="answer_non_negative_int",
                    passed=False,
                    detail=f"not int-like: {answer!r}",
                )
            )
    elif metric_id == "net_revenue":
        try:
            Decimal(str(answer))
            checks.append(ValidationCheck(name="answer_decimal", passed=True, detail=str(answer)))
        except (InvalidOperation, ValueError):
            checks.append(
                ValidationCheck(
                    name="answer_decimal",
                    passed=False,
                    detail=f"not decimal-like: {answer!r}",
                )
            )
    return checks
