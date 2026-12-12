"""Intent reliability regressions (Loop reliability)."""

from __future__ import annotations

from datetime import date

from contextguard.intent_resolver import resolve_intent


def test_july_iso_boundary_through_july() -> None:
    intent = resolve_intent("How many studios activated on or after 2026-07-01 through July?")
    assert intent.metric_id == "studio_activation"
    assert not intent.needs_clarification
    assert intent.window_start == date(2026, 7, 1)
    assert intent.window_end == date(2026, 8, 1)


def test_explicit_month_year() -> None:
    intent = resolve_intent("How many studios activated in November 2026?")
    assert intent.window_start == date(2026, 11, 1)
    assert intent.window_end == date(2026, 12, 1)


def test_quarter_reporting() -> None:
    intent = resolve_intent("What was FitOps net revenue in Q3 2026?")
    assert intent.metric_id == "net_revenue"
    assert intent.window_start == date(2026, 7, 1)
    assert intent.window_end == date(2026, 10, 1)


def test_policy_definition_without_window() -> None:
    intent = resolve_intent("What is the FitOps studio activation policy v2 definition?")
    assert intent.intent_kind == "definition"
    assert intent.metric_id == "studio_activation"
    assert not intent.needs_clarification
    assert intent.window_start is None


def test_policy_effective_date_question() -> None:
    intent = resolve_intent("Which activation policy applies on 2026-07-01?")
    assert intent.intent_kind == "policy_effective_date"
    assert intent.as_of_date == date(2026, 7, 1)
    assert not intent.needs_clarification


def test_demo_exclusion_with_month_year() -> None:
    intent = resolve_intent("Confirm November 2026 net revenue excludes demo/test accounts")
    assert intent.metric_id == "net_revenue"
    assert intent.window_start == date(2026, 11, 1)
    assert not intent.needs_clarification


def test_approved_vs_published_eligibility_with_year() -> None:
    intent = resolve_intent(
        "How many apps were published in 2026? Approved but unpublished apps must not count."
    )
    assert intent.metric_id == "app_publication"
    assert intent.window_start == date(2026, 1, 1)
    assert intent.window_end == date(2027, 1, 1)
    assert not intent.needs_clarification


def test_ambiguous_numerical_needs_clarification() -> None:
    intent = resolve_intent("How many studios activated recently?")
    assert intent.needs_clarification
    assert intent.metric_id == "studio_activation"


def test_month_without_year_clarifies() -> None:
    intent = resolve_intent("Confirm November net revenue excludes demo/test accounts")
    assert intent.needs_clarification or intent.unsupported


def test_unsupported_date_phrasing() -> None:
    intent = resolve_intent("How many studios activated last fiscal fortnight?")
    assert intent.needs_clarification or intent.unsupported
