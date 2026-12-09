# apps/agent/tools/sql_validator.py
"""
5-Layer Secured sqlglot AST Validator for Text-to-SQL Execution.
Rejects write/DDL operations, prevents catalog access, enforces multi-tenant isolation,
and caps maximum rows returned.
"""
import re
from typing import Dict, Any, Tuple, Optional
import sqlglot
from sqlglot import exp

FORBIDDEN_EXPRESSION_TYPES = (
    exp.Drop,
    exp.Delete,
    exp.Update,
    exp.Insert,
    exp.Alter,
    exp.Create,
    exp.Command,
)

FORBIDDEN_CATALOG_PREFIXES = (
    "pg_",
    "information_schema",
    "pg_catalog",
    "sqlite_",
)

PERMITTED_TABLES = {
    "v_order_profit_analytics",
    "v_daily_category_kpis",
    "orders",
    "order_items",
    "products",
    "categories",
    "customers",
    "inventory",
    "coupons",
}

MAX_ROW_LIMIT = 500
DEFAULT_ROW_LIMIT = 50
_SAFE_TENANT_RE = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")


class SQLSecurityError(Exception):
    """Raised when an executed query fails AST security verification."""
    pass


def validate_and_sanitize_sql(
    sql: str,
    tenant_id: str = "tenant-demo-01",
    target_dialect: str = "postgres",
) -> Tuple[str, Dict[str, Any]]:
    """
    Validates SQL using sqlglot AST parsing and enforces:
    1. Multi-statement blocking
    2. Read-only operation enforcement (blocks DROP, DELETE, UPDATE, INSERT, ALTER)
    3. System catalog access blocking (pg_catalog, information_schema, sqlite_*)
    4. Strict table whitelisting (allowing CTE aliases, blocking sensitive tables)
    5. Per-SELECT multi-tenant isolation (qualified tenant_id = ...)
    6. Row cap enforcement (max 500 rows)
    """
    if not tenant_id or not _SAFE_TENANT_RE.match(tenant_id):
        raise SQLSecurityError("Invalid tenant_id format.")

    clean_sql = sql.strip().rstrip(";").strip()
    if not clean_sql:
        raise SQLSecurityError("Empty SQL query.")

    # 1. Multi-statement check
    if ";" in clean_sql:
        raise SQLSecurityError("Multi-statement queries separated by semicolon ';' are strictly prohibited.")

    # 2. Parse AST using sqlglot
    try:
        parsed = sqlglot.parse_one(clean_sql, read="postgres")
    except Exception as exc:
        raise SQLSecurityError(f"SQL syntax could not be parsed: {str(exc)}")

    # 3. Check for forbidden operations
    for node in parsed.walk():
        if isinstance(node, FORBIDDEN_EXPRESSION_TYPES):
            raise SQLSecurityError(
                f"Forbidden SQL operation detected: {type(node).__name__.upper()}. Only SELECT is permitted."
            )

    # Must be a Select or Union of Selects
    if not isinstance(parsed, (exp.Select, exp.Union)):
        raise SQLSecurityError("Query must be a SELECT statement.")

    # 4. Collect CTE aliases and strictly validate all referenced tables
    cte_names = {
        cte.alias_or_name.lower()
        for cte in parsed.find_all(exp.CTE)
        if cte.alias_or_name
    }

    referenced_tables = []
    for table_node in parsed.find_all(exp.Table):
        tbl_name = table_node.name.lower()
        if not tbl_name:
            continue

        for prefix in FORBIDDEN_CATALOG_PREFIXES:
            if tbl_name.startswith(prefix):
                raise SQLSecurityError(f"Access to internal system catalog '{tbl_name}' is blocked.")

        if tbl_name in cte_names:
            continue

        if tbl_name not in PERMITTED_TABLES:
            raise SQLSecurityError(
                f"Access to table '{tbl_name}' is not permitted. Allowed tables: {sorted(PERMITTED_TABLES)}"
            )

        referenced_tables.append(tbl_name)

    if not referenced_tables:
        raise SQLSecurityError("Query must reference at least one permitted table.")

    # 5. Enforce / Verify LIMIT clause on outer query
    limit_node = parsed.args.get("limit")
    if limit_node:
        try:
            current_limit = int(limit_node.expression.this)
            if current_limit > MAX_ROW_LIMIT or current_limit <= 0:
                parsed = parsed.limit(MAX_ROW_LIMIT)
        except Exception:
            parsed = parsed.limit(MAX_ROW_LIMIT)
    else:
        parsed = parsed.limit(DEFAULT_ROW_LIMIT)

    # 6. Multi-Tenant isolation enforcement on EVERY SELECT node (including subqueries/CTEs/UNION)
    for select_node in parsed.find_all(exp.Select):
        direct_tables = []
        from_clause = select_node.args.get("from_")
        if from_clause and isinstance(from_clause.this, exp.Table):
            direct_tables.append(from_clause.this)
        for join in select_node.args.get("joins") or []:
            if isinstance(join.this, exp.Table):
                direct_tables.append(join.this)

        for tbl in direct_tables:
            tbl_name = tbl.name.lower()
            if tbl_name in PERMITTED_TABLES:
                qualifier = tbl.alias_or_name or tbl.name
                select_node.where(f"{qualifier}.tenant_id = '{tenant_id}'", copy=False)

    dialect = "sqlite" if target_dialect == "sqlite" else "postgres"
    sanitized_sql = parsed.sql(dialect=dialect)

    return sanitized_sql, {
        "is_safe": True,
        "referenced_tables": sorted(set(referenced_tables)),
        "max_limit_enforced": MAX_ROW_LIMIT,
        "tenant_id_isolated": tenant_id,
        "dialect": dialect,
    }
