"""Serialize GuardedAnswer for CLI / artifacts."""

from __future__ import annotations

import json
from decimal import Decimal
from typing import Any

from contextguard.models import GuardedAnswer


def _jsonable(value: Any) -> Any:
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, dict):
        return {k: _jsonable(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_jsonable(v) for v in value]
    return value


def answer_to_dict(answer: GuardedAnswer) -> dict[str, Any]:
    return _jsonable(answer.model_dump(mode="json"))


def answer_to_json(answer: GuardedAnswer, *, indent: int = 2) -> str:
    return json.dumps(answer_to_dict(answer), indent=indent, default=str) + "\n"
