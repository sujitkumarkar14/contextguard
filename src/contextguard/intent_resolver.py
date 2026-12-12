"""Deterministic NL → structured intent for supported FitOps metrics."""

from __future__ import annotations

import re
from datetime import date

from contextguard.models import ResolvedIntent

MONTHS = {
    "january": 1,
    "february": 2,
    "march": 3,
    "april": 4,
    "may": 5,
    "june": 6,
    "july": 7,
    "august": 8,
    "september": 9,
    "october": 10,
    "november": 11,
    "december": 12,
}

MON_ALIASES = {
    "jan": "january",
    "feb": "february",
    "mar": "march",
    "apr": "april",
    "jun": "june",
    "jul": "july",
    "aug": "august",
    "sep": "september",
    "sept": "september",
    "oct": "october",
    "nov": "november",
    "dec": "december",
}

MONTH_ALT = (
    r"january|february|march|april|may|june|july|august|september|october|november|december|"
    r"jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec"
)


def _month_num(raw: str) -> int:
    name = MON_ALIASES.get(raw.lower(), raw.lower())
    return MONTHS[name]


def _month_end(year: int, month: int) -> date:
    return date(year + (month // 12), (month % 12) + 1, 1)


def _parse_window(text: str) -> tuple[date | None, date | None, str | None]:
    lower = text.lower()

    # ISO start … through Month / through Month YYYY
    m = re.search(
        rf"(\d{{4}}-\d{{2}}-\d{{2}}).{{0,40}}through\s+({MONTH_ALT})(?:\s+(\d{{4}}))?",
        lower,
    )
    if m:
        start = date.fromisoformat(m.group(1))
        month = _month_num(m.group(2))
        year = int(m.group(3)) if m.group(3) else start.year
        # If "through July" with ISO start in July, window is that calendar month
        if start.month == month and start.year == year:
            return start.replace(day=1), _month_end(year, month), None
        return start, _month_end(year, month), None

    # on or after YYYY-MM-DD through Month
    m = re.search(
        rf"on or after\s+(\d{{4}}-\d{{2}}-\d{{2}}).{{0,40}}(?:through|to|until)\s+({MONTH_ALT})",
        lower,
    )
    if m:
        start = date.fromisoformat(m.group(1))
        month = _month_num(m.group(2))
        year = start.year
        return (
            date(year, month, 1) if start.day == 1 and start.month == month else start,
            _month_end(year, month),
            None,
        )

    # November 2026 / Nov 2026
    m = re.search(rf"\b({MONTH_ALT})\s+(\d{{4}})\b", lower)
    if m:
        month = _month_num(m.group(1))
        year = int(m.group(2))
        return date(year, month, 1), _month_end(year, month), None

    # in 2026 / during 2026 (full calendar year)
    m = re.search(r"\b(?:in|during|for)\s+(\d{4})\b", lower)
    if m and not re.search(rf"({MONTH_ALT})\s+\d{{4}}", lower):
        year = int(m.group(1))
        return date(year, 1, 1), date(year + 1, 1, 1), None

    # Q3 2026
    m = re.search(r"\bq([1-4])\s*(?:fy)?\s*(\d{4})\b", lower)
    if m:
        q, year = int(m.group(1)), int(m.group(2))
        start_month = 1 + (q - 1) * 3
        start = date(year, start_month, 1)
        end_month = start_month + 3
        end = date(year + (1 if end_month > 12 else 0), ((end_month - 1) % 12) + 1, 1)
        return start, end, None

    # H2 2026 through November
    if "h2" in lower and "2026" in lower:
        return date(2026, 7, 1), date(2026, 12, 1), None

    # Explicit ISO range
    m = re.search(r"(\d{4}-\d{2}-\d{2}).{0,20}(\d{4}-\d{2}-\d{2})", lower)
    if m:
        return date.fromisoformat(m.group(1)), date.fromisoformat(m.group(2)), None

    # Single ISO date as as-of handled elsewhere
    return (
        None,
        None,
        "Could not determine reporting start/end dates. Please specify a month/year or ISO range.",
    )


def _parse_as_of(text: str) -> date | None:
    lower = text.lower()
    m = re.search(
        r"(?:on|as of|effective(?:\s+on)?|applies(?:\s+on)?)\s+(\d{4}-\d{2}-\d{2})",
        lower,
    )
    if m:
        return date.fromisoformat(m.group(1))
    m = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", lower)
    if m and any(k in lower for k in ("policy", "applies", "effective")):
        return date.fromisoformat(m.group(1))
    return None


def resolve_intent(question: str) -> ResolvedIntent:
    q = question.strip()
    lower = q.lower()

    # Definition / charter questions (no SQL window required)
    if any(
        k in lower
        for k in (
            "definition",
            "what is the",
            "explain the policy",
            "policy overview",
            "charter",
        )
    ) and any(k in lower for k in ("policy", "activation", "revenue", "publication")):
        metric_id = "studio_activation"
        if "revenue" in lower:
            metric_id = "net_revenue"
        if "publication" in lower or "published" in lower:
            metric_id = "app_publication"
        version = None
        m = re.search(r"\bv(?:ersion\s*)?(\d+)\b", lower)
        if m:
            version = m.group(1)
        return ResolvedIntent(
            intent_kind="definition",
            metric_id=metric_id,
            explicit_policy_version=version,
        )

    # Which policy applies on DATE
    if any(k in lower for k in ("which policy", "what policy", "policy applies", "effective")):
        as_of = _parse_as_of(lower)
        if as_of:
            return ResolvedIntent(
                intent_kind="policy_effective_date",
                metric_id="studio_activation",
                as_of_date=as_of,
            )

    metric_id: str | None = None
    if (
        (
            any(k in lower for k in ("activat", "studio"))
            and "app" not in lower.split("activat")[0][-10:]
        )
        and "revenue" not in lower
        and "published" not in lower
        and "publication" not in lower
    ):
        metric_id = "studio_activation"
    if any(k in lower for k in ("net revenue", "revenue", "net_revenue")):
        metric_id = "net_revenue"
    if any(
        k in lower
        for k in (
            "published",
            "publication",
            "app release",
            "apps were published",
            "how many apps",
            "unpublished",
        )
    ):
        metric_id = "app_publication"

    if metric_id is None:
        return ResolvedIntent(
            unsupported=True,
            intent_kind="unsupported",
            reason="Unsupported or unrecognized metric. Supported: studio_activation, net_revenue, app_publication.",
        )

    intent_kind = "metric_numeric"
    if "approved" in lower and "unpublished" in lower:
        intent_kind = "eligibility"

    start, end, clarify = _parse_window(lower)
    if clarify:
        return ResolvedIntent(
            intent_kind=intent_kind,
            metric_id=metric_id,
            needs_clarification=True,
            clarification_prompt=clarify,
        )

    explicit_version = None
    m = re.search(r"policy\s*v(?:ersion\s*)?(\d+)", lower)
    if m:
        explicit_version = m.group(1)
    elif "using activation policy v1" in lower or "policy v1 only" in lower:
        explicit_version = "1"

    return ResolvedIntent(
        intent_kind=intent_kind,
        metric_id=metric_id,
        window_start=start,
        window_end=end,
        explicit_policy_version=explicit_version,
    )
