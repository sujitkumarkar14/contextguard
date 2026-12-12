"""Deterministic SQL AST validation for ContextGuard (BigQuery dialect via SQLGlot)."""

from __future__ import annotations

from dataclasses import dataclass, field

import sqlglot
from sqlglot import exp

from contextguard.models import BusinessContract

FORBIDDEN_TYPES = (
    exp.Insert,
    exp.Update,
    exp.Delete,
    exp.Drop,
    exp.Create,
    exp.Alter,
    exp.Command,
    exp.TruncateTable,
)


@dataclass
class SqlValidationResult:
    ok: bool
    reasons: list[str] = field(default_factory=list)
    tables: list[str] = field(default_factory=list)
    statement_count: int = 0


def _ident(value: object) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        return value
    name = getattr(value, "name", None)
    if isinstance(name, str) and name:
        return name
    text = getattr(value, "this", None)
    if isinstance(text, str) and text:
        return text
    return str(value)


def _table_name(node: exp.Table) -> str:
    parts = [p for p in (_ident(node.catalog), _ident(node.db), _ident(node.this)) if p]
    return ".".join(parts)


def _with_node(tree: exp.Expression) -> exp.With | None:
    """SQLGlot stores WITH on Select as args['with_'] (not 'with')."""
    with_expr = tree.args.get("with_") or tree.args.get("with")
    if isinstance(with_expr, exp.With):
        return with_expr
    found = tree.find(exp.With)
    return found if isinstance(found, exp.With) else None


def _strip_with(tree: exp.Expression) -> exp.Expression:
    main = tree.copy()
    if "with_" in main.args and main.args.get("with_") is not None:
        main.set("with_", None)
    if "with" in main.args and main.args.get("with") is not None:
        main.set("with", None)
    return main


def _cte_definitions(tree: exp.Expression) -> dict[str, exp.Expression]:
    ctes: dict[str, exp.Expression] = {}
    with_expr = _with_node(tree)
    if with_expr is None:
        return ctes
    for cte in with_expr.expressions:
        alias = _ident(cte.alias_or_name) or _ident(getattr(cte, "alias", None))
        if alias and cte.this is not None:
            ctes[alias.lower()] = cte.this
    return ctes


def _referenced_cte_names(root: exp.Expression, cte_map: dict[str, exp.Expression]) -> set[str]:
    """Transitively collect CTEs reachable from the main query (unused CTEs excluded)."""
    main = _strip_with(root)
    found: set[str] = set()

    def walk(node: exp.Expression) -> None:
        for table in node.find_all(exp.Table):
            name = (_ident(table.this) or "").lower()
            if name in cte_map and name not in found:
                found.add(name)
                walk(cte_map[name])

    walk(main)
    return found


def _active_fragments(
    tree: exp.Expression,
) -> list[exp.Expression]:
    cte_map = _cte_definitions(tree)
    referenced = _referenced_cte_names(tree, cte_map)
    fragments: list[exp.Expression] = [_strip_with(tree)]
    for name in referenced:
        fragments.append(cte_map[name])
    return fragments


def _eq_has_account_production(node: exp.EQ) -> bool:
    left = node.left.sql(dialect="bigquery").lower() if node.left else ""
    right = node.right.sql(dialect="bigquery").lower() if node.right else ""
    return ("account_type" in left and "production" in right) or (
        "account_type" in right and "production" in left
    )


def _sql_contains_production_predicate(fragments: list[exp.Expression]) -> bool:
    for frag in fragments:
        for node in frag.find_all(exp.EQ):
            if _eq_has_account_production(node):
                return True
    return False


def _has_or_true_bypass(fragments: list[exp.Expression]) -> bool:
    for frag in fragments:
        for node in frag.find_all(exp.Or):
            for side in (node.left, node.right):
                if side is None:
                    continue
                if isinstance(side, exp.Boolean) and side.this is True:
                    return True
                sql = side.sql(dialect="bigquery").lower()
                if sql in {"true", "(true)", "1 = 1", "1=1"}:
                    return True
    return False


def _payment_predicates_present(fragments: list[exp.Expression]) -> bool:
    """Require charge + succeeded somewhere on the active query path (not unused CTEs)."""
    for frag in fragments:
        sql = frag.sql(dialect="bigquery").lower()
        if "charge" in sql and "succeeded" in sql:
            return True
    return False


def _payment_only_in_unused_cte(tree: exp.Expression) -> bool:
    """True when payment tokens appear only in unreferenced CTEs."""
    cte_map = _cte_definitions(tree)
    if not cte_map:
        return False
    referenced = _referenced_cte_names(tree, cte_map)
    unused = {n for n in cte_map if n not in referenced}
    if not unused:
        return False
    unused_has = False
    for name in unused:
        sql = cte_map[name].sql(dialect="bigquery").lower()
        if "charge" in sql and "succeeded" in sql:
            unused_has = True
            break
    if not unused_has:
        return False
    active = _active_fragments(tree)
    return not _payment_predicates_present(active)


def validate_sql(
    sql: str,
    contract: BusinessContract,
    *,
    allowed_datasets: set[str] | None = None,
    expected_policy_version: str | None = None,
    allowed_tenant_ids: list[str] | None = None,
) -> SqlValidationResult:
    """Validate untrusted SQL against a limited MVP grammar and contract allowlists."""
    reasons: list[str] = []
    if not sql or not sql.strip():
        return SqlValidationResult(ok=False, reasons=["empty SQL"])

    try:
        statements = sqlglot.parse(sql, read="bigquery")
    except Exception as exc:  # noqa: BLE001
        return SqlValidationResult(ok=False, reasons=[f"parse_error: {exc}"])

    statements = [s for s in statements if s is not None]
    if len(statements) != 1:
        return SqlValidationResult(
            ok=False,
            reasons=[f"expected exactly one statement, got {len(statements)}"],
            statement_count=len(statements),
        )

    tree = statements[0]
    if not (isinstance(tree, exp.Select) or tree.find(exp.Select)):
        reasons.append("only SELECT (optionally WITH) statements are allowed")

    for forbidden in FORBIDDEN_TYPES:
        if tree.find(forbidden):
            reasons.append(f"forbidden statement type: {forbidden.__name__}")

    stripped = sql.strip().rstrip(";")
    if ";" in stripped:
        reasons.append("multiple statements / script detected")

    fragments = _active_fragments(tree)
    tables = sorted({_table_name(t) for frag in fragments for t in frag.find_all(exp.Table)})
    # Also reject tables in unused CTEs (still present in SQL)
    all_tables = sorted({_table_name(t) for t in tree.find_all(exp.Table)})
    allowed_tables = set(contract.source_tables)
    for table in all_tables:
        short = table.split(".")[-1]
        # CTE aliases are not physical tables
        cte_names = set(_cte_definitions(tree))
        if short.lower() in cte_names:
            continue
        if short not in allowed_tables and table not in allowed_tables:
            reasons.append(f"unapproved table: {table}")
        if allowed_datasets:
            parts = table.split(".")
            if len(parts) >= 2 and parts[-2] not in allowed_datasets:
                reasons.append(f"unapproved dataset in table ref: {table}")

    exclude = set(contract.access.exclude_account_types or [])
    if "demo" in exclude or "test" in exclude:
        if not _sql_contains_production_predicate(fragments):
            reasons.append("missing required production account_type predicate")

    if contract.requires_successful_first_payment:
        if _payment_only_in_unused_cte(tree):
            reasons.append(
                "required payment predicates appear only in unused CTE (not on query path)"
            )
        elif not _payment_predicates_present(fragments):
            reasons.append("missing successful first-payment predicates required by policy")
        if _has_or_true_bypass(fragments):
            reasons.append("suspicious OR bypass around payment predicate")

    if expected_policy_version and contract.policy_version != expected_policy_version:
        reasons.append(
            f"proposal policy {expected_policy_version} mismatches resolved {contract.policy_version}"
        )

    # Aggregation shape checks on active path
    active_sql = " ".join(f.sql(dialect="bigquery").lower() for f in fragments)
    if contract.aggregation.function == "count_distinct" and "count" not in active_sql:
        reasons.append("expected COUNT aggregation for metric")
    if contract.aggregation.function in {"sum_signed", "sum"} and "sum" not in active_sql:
        reasons.append("expected SUM aggregation for metric")

    # Reporting window markers
    if ">=" not in active_sql or "<" not in active_sql:
        if "@start_date" not in active_sql and "start_date" not in active_sql:
            reasons.append("missing inclusive start date bound")
        if "@end_date" not in active_sql and "end_date" not in active_sql:
            reasons.append("missing exclusive end date bound")

    if allowed_tenant_ids is not None:
        # If scope is tenant-restricted, SQL must not select unrestricted tenants without filter.
        # Application gate still primary; this rejects obvious cross-tenant probes when scoped.
        for frag in fragments:
            for lit in frag.find_all(exp.Literal):
                if lit.is_string:
                    val = str(lit.this)
                    if val.startswith("tenant_") and val not in allowed_tenant_ids:
                        reasons.append(f"unauthorized tenant literal: {val}")

    for func in tree.find_all(exp.Anonymous):
        name = (func.name or "").lower()
        if name in {"javascript", "remote_function"}:
            reasons.append(f"unapproved function: {name}")

    ok = len(reasons) == 0
    return SqlValidationResult(
        ok=ok,
        reasons=reasons,
        tables=tables or all_tables,
        statement_count=len(statements),
    )
