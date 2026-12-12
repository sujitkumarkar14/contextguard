"""Deterministic SQL AST validation for ContextGuard (BigQuery dialect via SQLGlot).

Bounded grammar: SELECT / WITH + supported contract patterns. Unsupported shapes
are rejected. This is not universal SQL semantic equivalence.
"""

from __future__ import annotations

import re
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

UNSUPPORTED_SET_OPS = (exp.Union, exp.Intersect, exp.Except)

# Machine-checkable required_conditions: column = 'literal'
_SIMPLE_EQ = re.compile(
    r"^\s*(?:[\w.]+\.)?([A-Za-z_][\w]*)\s*=\s*'([^']*)'\s*$",
    re.IGNORECASE,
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


def _split_table(name: str) -> tuple[str | None, str | None, str]:
    parts = name.split(".")
    if len(parts) >= 3:
        return parts[0], parts[1], parts[-1]
    if len(parts) == 2:
        return None, parts[0], parts[1]
    return None, None, parts[0]


def _with_node(tree: exp.Expression) -> exp.With | None:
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


def _active_fragments(tree: exp.Expression) -> list[exp.Expression]:
    cte_map = _cte_definitions(tree)
    referenced = _referenced_cte_names(tree, cte_map)
    fragments: list[exp.Expression] = [_strip_with(tree)]
    for name in referenced:
        fragments.append(cte_map[name])
    return fragments


def _outer_selects(frag: exp.Expression) -> list[exp.Select]:
    if isinstance(frag, exp.Select):
        return [frag]
    # Prefer top-level select; avoid descending into subqueries first.
    for node in frag.walk():
        if isinstance(node, exp.Select):
            return [node]
    return []


def _top_level_where(select: exp.Select) -> exp.Expression | None:
    where = select.args.get("where")
    if where is None:
        return None
    return where.this if isinstance(where, exp.Where) else where


def _column_name(node: exp.Expression | None) -> str | None:
    if node is None:
        return None
    if isinstance(node, exp.Column):
        return (_ident(node.this) or "").lower() or None
    if isinstance(node, exp.Anonymous):
        return None
    # DATE(col), CAST(col AS …)
    if isinstance(node, (exp.Cast, exp.Anonymous)) or node.__class__.__name__ in {
        "Date",
        "TsOrDsToDate",
    }:
        inner = node.this if hasattr(node, "this") else None
        if isinstance(inner, exp.Expression):
            return _column_name(inner)
    # Dialect DATE() may be Func
    if isinstance(node, exp.Func):
        if (node.sql_name() or "").lower() == "date" and node.expressions:
            return _column_name(node.expressions[0])
        if node.this is not None:
            return _column_name(node.this)  # type: ignore[arg-type]
    text = node.sql(dialect="bigquery").lower()
    # fallback: last identifier token
    m = re.search(r"([a-z_][a-z0-9_]*)$", text.replace("`", ""))
    return m.group(1) if m else None


def _literal_str(node: exp.Expression | None) -> str | None:
    if node is None:
        return None
    if isinstance(node, exp.Literal) and node.is_string:
        return str(node.this)
    return None


def _eq_matches(node: exp.EQ, column: str, value: str) -> bool:
    col = column.lower()
    val = value.lower()
    left_col = _column_name(node.left)
    right_col = _column_name(node.right)
    left_lit = _literal_str(node.left)
    right_lit = _literal_str(node.right)
    if left_col == col and right_lit is not None and right_lit.lower() == val:
        return True
    if right_col == col and left_lit is not None and left_lit.lower() == val:
        return True
    return False


def _under_or_true(node: exp.Expression) -> bool:
    """True if node sits under an OR whose other side is TRUE / tautology."""
    parent = node.parent
    while parent is not None:
        if isinstance(parent, exp.Or):
            for side in (parent.left, parent.right):
                if side is None or side is node:
                    continue
                if isinstance(side, exp.Boolean) and side.this is True:
                    return True
                sql = side.sql(dialect="bigquery").lower()
                if sql in {"true", "(true)", "1 = 1", "1=1"}:
                    return True
        # stop at select boundary
        if isinstance(parent, exp.Select):
            break
        parent = parent.parent
    return False


def _where_has_eq(fragments: list[exp.Expression], column: str, value: str) -> bool:
    """Require EQ in a top-level WHERE (not SELECT list, not ineffective OR)."""
    for frag in fragments:
        for select in _outer_selects(frag):
            where = _top_level_where(select)
            if where is None:
                continue
            for eq in where.find_all(exp.EQ):
                # Ignore EQ inside subqueries nested under WHERE
                sub = eq.find_ancestor(exp.Subquery)
                if sub is not None and where.find(exp.Subquery) is not None:
                    # If the EQ lives inside a Subquery node under this WHERE, skip.
                    cur: exp.Expression | None = eq
                    inside_sub = False
                    while cur is not None and cur is not where:
                        if isinstance(cur, (exp.Subquery, exp.Select)) and cur is not select:
                            if isinstance(cur, exp.Subquery) or (
                                isinstance(cur, exp.Select) and cur.parent is not select
                            ):
                                inside_sub = True
                                break
                        cur = cur.parent
                    if inside_sub:
                        continue
                if _eq_matches(eq, column, value) and not _under_or_true(eq):
                    return True
    return False


def _eq_only_outside_where(fragments: list[exp.Expression], column: str, value: str) -> bool:
    """True when matching EQ exists in SELECT/projection but not effective WHERE."""
    if _where_has_eq(fragments, column, value):
        return False
    for frag in fragments:
        for eq in frag.find_all(exp.EQ):
            if _eq_matches(eq, column, value):
                return True
    return False


def _parse_simple_required(conditions: list[str]) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for raw in conditions:
        m = _SIMPLE_EQ.match(raw.strip())
        if m:
            out.append((m.group(1).lower(), m.group(2)))
    return out


def _eq_has_account_production(node: exp.EQ) -> bool:
    return _eq_matches(node, "account_type", "production")


def _sql_contains_production_predicate(fragments: list[exp.Expression]) -> bool:
    for frag in fragments:
        for select in _outer_selects(frag):
            where = _top_level_where(select)
            if where is None:
                continue
            for node in where.find_all(exp.EQ):
                if _eq_has_account_production(node) and not _under_or_true(node):
                    return True
        # Also allow production filter inside referenced CTE bodies' WHERE
        for node in frag.find_all(exp.EQ):
            if _eq_has_account_production(node) and not _under_or_true(node):
                # Prefer WHERE ancestry
                parent = node.parent
                while parent is not None:
                    if isinstance(parent, exp.Where):
                        return True
                    if isinstance(parent, exp.Select):
                        break
                    parent = parent.parent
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
    for frag in fragments:
        sql = frag.sql(dialect="bigquery").lower()
        if "charge" in sql and "succeeded" in sql:
            return True
    return False


def _payment_only_in_unused_cte(tree: exp.Expression) -> bool:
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


def _has_count_distinct(fragments: list[exp.Expression], measure: str) -> bool:
    measure_l = measure.lower()
    for frag in fragments:
        for count in frag.find_all(exp.Count):
            distinct = bool(count.args.get("distinct"))
            inner = count.this
            if isinstance(inner, exp.Distinct):
                distinct = True
                exprs = list(inner.expressions) or ([inner.this] if inner.this else [])
            else:
                exprs = [inner] if inner is not None else []
            if not distinct:
                continue
            if not exprs:
                return True
            for expr in exprs:
                col = _column_name(expr) if isinstance(expr, exp.Expression) else None
                if col == measure_l or measure_l in (expr.sql(dialect="bigquery").lower()):
                    return True
    return False


def _has_sum_signed(fragments: list[exp.Expression]) -> bool:
    """sum_signed requires SUM over a CASE (or equivalent signed expression), not bare SUM(col)."""
    for frag in fragments:
        for summ in frag.find_all(exp.Sum):
            inner = summ.this
            if inner is None:
                continue
            if inner.find(exp.Case) is not None:
                return True
            # SUM(charge) - SUM(refund) style: parent Sub / Add with multiple Sums handled below
            sql = inner.sql(dialect="bigquery").lower()
            if "case" in sql and ("when" in sql or "else" in sql):
                return True
        # Difference of sums
        for sub in frag.find_all(exp.Sub):
            if sub.find(exp.Sum) is not None:
                return True
    return False


def _has_sum(fragments: list[exp.Expression]) -> bool:
    return any(frag.find(exp.Sum) is not None for frag in fragments)


def _reporting_window_ok(fragments: list[exp.Expression], field: str) -> tuple[bool, bool]:
    """Return (has_inclusive_start, has_exclusive_end) on the reporting field."""
    field_l = field.lower()
    has_start = False
    has_end = False
    for frag in fragments:
        for node in frag.find_all(exp.GTE, exp.GT, exp.LT, exp.LTE):
            text = node.sql(dialect="bigquery").lower()
            if field_l not in text:
                continue
            if ">=" in text and ("@start_date" in text or "start_date" in text):
                has_start = True
            if "<" in text and ("@end_date" in text or "end_date" in text):
                has_end = True
    return has_start, has_end


def _join_table_pairs(fragments: list[exp.Expression]) -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    for frag in fragments:
        for join in frag.find_all(exp.Join):
            # join.this is the right table; left is sibling in From
            right = join.this
            if not isinstance(right, exp.Table):
                continue
            right_name = (_ident(right.this) or "").lower()
            # Find FROM table(s)
            select = join.find_ancestor(exp.Select)
            if select is None:
                continue
            from_ = select.args.get("from_")
            if from_ is None:
                continue
            left_table = from_.find(exp.Table)
            if left_table is None:
                continue
            left_name = (_ident(left_table.this) or "").lower()
            if left_name and right_name:
                pairs.append(tuple(sorted((left_name, right_name))))  # type: ignore[arg-type]
    return pairs


def validate_sql(
    sql: str,
    contract: BusinessContract,
    *,
    allowed_datasets: set[str] | None = None,
    allowed_project: str | None = None,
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

    for set_op in UNSUPPORTED_SET_OPS:
        if tree.find(set_op):
            reasons.append(f"unsupported SQL shape: {set_op.__name__} (bounded grammar)")

    stripped = sql.strip().rstrip(";")
    if ";" in stripped:
        reasons.append("multiple statements / script detected")

    fragments = _active_fragments(tree)
    tables = sorted({_table_name(t) for frag in fragments for t in frag.find_all(exp.Table)})
    all_tables = sorted({_table_name(t) for t in tree.find_all(exp.Table)})
    allowed_tables = set(contract.source_tables)
    cte_names = set(_cte_definitions(tree))

    for table in all_tables:
        catalog, dataset, short = _split_table(table)
        if short.lower() in cte_names:
            continue
        if short not in allowed_tables and table not in allowed_tables:
            reasons.append(f"unapproved table: {table}")
        if allowed_datasets and dataset is not None and dataset not in allowed_datasets:
            reasons.append(f"unapproved dataset in table ref: {table}")
        if catalog is not None:
            if allowed_project is None:
                reasons.append(
                    f"project-qualified table not allowed without allowed_project: {table}"
                )
            elif catalog != allowed_project:
                reasons.append(f"unapproved project in table ref: {table}")

    # Approved joins (when declared): every physical join pair among source tables must be approved
    if contract.approved_joins:
        approved_pairs = {
            tuple(
                sorted(
                    (
                        j.left_table.split(".")[-1].lower(),
                        j.right_table.split(".")[-1].lower(),
                    )
                )
            )
            for j in contract.approved_joins
        }
        for pair in _join_table_pairs(fragments):
            a, b = pair
            if a in cte_names or b in cte_names:
                continue
            if a in {t.lower() for t in allowed_tables} and b in {
                t.lower() for t in allowed_tables
            }:
                if pair not in approved_pairs:
                    reasons.append(f"unapproved join between {a} and {b}")

    exclude = set(contract.access.exclude_account_types or [])
    if "demo" in exclude or "test" in exclude:
        if not _sql_contains_production_predicate(fragments):
            reasons.append("missing required production account_type predicate")

    # Machine-checkable required_conditions (column = 'literal')
    for col, val in _parse_simple_required(contract.required_conditions):
        if col == "account_type" and val.lower() == "production":
            # already covered when exclude demo/test; still enforce for portable contracts
            if not _where_has_eq(fragments, col, val) and not _sql_contains_production_predicate(
                fragments
            ):
                reasons.append(f"missing required predicate in WHERE: {col} = '{val}'")
            continue
        if _where_has_eq(fragments, col, val):
            continue
        # Present but ineffective (OR TRUE) vs only in SELECT/subquery vs missing
        bypassed = False
        for frag in fragments:
            for select in _outer_selects(frag):
                where = _top_level_where(select)
                if where is None:
                    continue
                for eq in where.find_all(exp.EQ):
                    if _eq_matches(eq, col, val) and _under_or_true(eq):
                        bypassed = True
                        break
            if bypassed:
                break
        if bypassed:
            reasons.append(
                f"required predicate {col} = '{val}' is ineffective due to OR TRUE bypass"
            )
        elif _eq_only_outside_where(fragments, col, val):
            reasons.append(
                f"required predicate {col} = '{val}' appears outside effective WHERE "
                "(SELECT/literal/subquery does not satisfy)"
            )
        else:
            reasons.append(f"missing required predicate in WHERE: {col} = '{val}'")

    if contract.requires_successful_first_payment:
        if _payment_only_in_unused_cte(tree):
            reasons.append(
                "required payment predicates appear only in unused CTE (not on query path)"
            )
        elif not _payment_predicates_present(fragments):
            reasons.append("missing successful first-payment predicates required by policy")
        if _has_or_true_bypass(fragments):
            reasons.append("suspicious OR bypass around payment predicate")
    elif _has_or_true_bypass(fragments) and _parse_simple_required(contract.required_conditions):
        # OR TRUE next to required predicates is never acceptable
        reasons.append("suspicious OR TRUE bypass in filter predicates")

    if expected_policy_version and contract.policy_version != expected_policy_version:
        reasons.append(
            f"proposal policy {expected_policy_version} mismatches resolved {contract.policy_version}"
        )

    # Aggregation shape (AST)
    agg_fn = (contract.aggregation.function or "").lower()
    measure = contract.aggregation.measure
    if agg_fn == "count_distinct":
        if not _has_count_distinct(fragments, measure):
            reasons.append(
                f"expected COUNT(DISTINCT {measure}) aggregation for count_distinct contract"
            )
    elif agg_fn == "sum_signed":
        if not _has_sum_signed(fragments):
            reasons.append(
                "expected signed SUM (CASE/polarity or difference of SUMs) for sum_signed contract"
            )
    elif agg_fn == "sum":
        if not _has_sum(fragments):
            reasons.append("expected SUM aggregation for metric")
    elif agg_fn == "count":
        if not any(frag.find(exp.Count) for frag in fragments):
            reasons.append("expected COUNT aggregation for metric")

    # Reporting window on declared field
    field = contract.reporting_window.field
    has_start, has_end = _reporting_window_ok(fragments, field)
    if not has_start:
        reasons.append(
            f"missing inclusive start bound on reporting field '{field}' "
            "(>= @start_date / start_date)"
        )
    if not has_end:
        reasons.append(
            f"missing exclusive end bound on reporting field '{field}' (< @end_date / end_date)"
        )

    if allowed_tenant_ids is not None:
        # Tenant-scoped SQL rewriting is not implemented; callers must fail closed instead.
        reasons.append(
            "tenant-restricted validation is fail-closed: "
            "allowed_tenant_ids was provided but tenant filter rewriting is unsupported"
        )

    for func in tree.find_all(exp.Anonymous):
        name = (func.name or "").lower()
        if name in {"javascript", "remote_function"}:
            reasons.append(f"unapproved function: {name}")

    # Deduplicate reasons while preserving order
    deduped: list[str] = []
    seen: set[str] = set()
    for r in reasons:
        if r not in seen:
            seen.add(r)
            deduped.append(r)

    ok = len(deduped) == 0
    return SqlValidationResult(
        ok=ok,
        reasons=deduped,
        tables=tables or all_tables,
        statement_count=len(statements),
    )
