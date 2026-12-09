# backend/tests/test_stage1_agent_sql.py
"""Stage 1 Verification: SQL AST Security, Live DB Text-to-SQL, and Tool-Calling Agent."""
from typing import Any, List
import pytest
from langchain_core.messages import AIMessage, HumanMessage
from sqlalchemy import create_engine, text

from apps.agent.tools.sql_validator import SQLSecurityError, validate_and_sanitize_sql
from backend.agent.erp_agent import build_erp_agent
from backend.agent.generative_advisor import AI_OFFLINE_MESSAGE
from backend.agent.tools.sql_tool import execute_live_sql, get_live_schema_context


def _make_test_sqlite_engine():
    eng = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    with eng.begin() as conn:
        conn.execute(text("""
            CREATE TABLE products (
                id TEXT PRIMARY KEY,
                tenant_id TEXT NOT NULL,
                name_ar TEXT NOT NULL,
                price REAL NOT NULL,
                stock_qty INTEGER DEFAULT 0
            )
        """))
        conn.execute(text("""
            CREATE TABLE users (
                id TEXT PRIMARY KEY,
                tenant_id TEXT NOT NULL,
                email TEXT NOT NULL,
                password_hash TEXT NOT NULL
            )
        """))
        conn.execute(text("""
            INSERT INTO products (id, tenant_id, name_ar, price, stock_qty) VALUES
            ('p1', 'tenant-a', 'لابتوب ديل', 25000.0, 5),
            ('p2', 'tenant-a', 'سماعة سوني', 3500.0, 12),
            ('p3', 'tenant-b', 'منتج مستأجر آخر', 99999.0, 1)
        """))
        conn.execute(text("""
            INSERT INTO users (id, tenant_id, email, password_hash) VALUES
            ('u1', 'tenant-a', 'owner@a.com', 'secret')
        """))
    return eng


def test_sql_validator_blocks_unpermitted_and_writes():
    for bad_sql in [
        "DROP TABLE products",
        "DELETE FROM products WHERE id = 'p1'",
        "SELECT * FROM products; SELECT * FROM users",
        "SELECT * FROM sqlite_master",
        "SELECT email, password_hash FROM users",
        "SELECT * FROM store_settings",
    ]:
        with pytest.raises(SQLSecurityError):
            validate_and_sanitize_sql(bad_sql, tenant_id="tenant-a", target_dialect="sqlite")


def test_sql_validator_enforces_tenant_isolation_and_cte():
    sql = (
        "WITH high_price AS (SELECT id, name_ar, price FROM products WHERE tenant_id = 'tenant-b') "
        "SELECT * FROM high_price"
    )
    sanitized, meta = validate_and_sanitize_sql(sql, tenant_id="tenant-a", target_dialect="sqlite")
    assert "products" in meta["referenced_tables"]
    assert "tenant-a" in sanitized


def test_live_sql_tool_executes_and_isolates_tenant():
    eng = _make_test_sqlite_engine()
    schema_txt = get_live_schema_context(db_engine=eng)
    assert "products:" in schema_txt
    assert "users:" not in schema_txt

    res = execute_live_sql(
        sql="SELECT name_ar, price FROM products ORDER BY price DESC",
        tenant_id="tenant-a",
        db_engine=eng,
    )
    assert res["status"] == "success"
    assert res["row_count"] == 2
    assert all(r["name_ar"] != "منتج مستأجر آخر" for r in res["rows"])
    assert res["rows"][0]["name_ar"] == "لابتوب ديل"


def test_live_sql_tool_returns_error_for_self_correction():
    eng = _make_test_sqlite_engine()
    res = execute_live_sql(
        sql="SELECT nonexistent_col FROM products",
        tenant_id="tenant-a",
        db_engine=eng,
    )
    assert res["status"] == "error"
    assert res["error_type"] == "execution"
    assert "nonexistent_col" in res["error"]


class _StubToolCallingLLM:
    """Simulates a real tool-calling LLM: bad SQL -> DB error -> corrected SQL -> final answer."""

    def __init__(self):
        self.calls = 0

    def bind_tools(self, tools: List[Any]):
        return self

    def invoke(self, messages: List[Any]):
        self.calls += 1
        if self.calls == 1:
            return AIMessage(
                content="",
                tool_calls=[{
                    "id": "call_1",
                    "name": "run_sql_query",
                    "args": {"sql": "SELECT wrong_column FROM products", "chart_type": "table"},
                }],
            )
        if self.calls == 2:
            # Verify the DB error was fed back to the LLM!
            last_tool_msg = messages[-1].content
            assert "wrong_column" in last_tool_msg
            return AIMessage(
                content="",
                tool_calls=[{
                    "id": "call_2",
                    "name": "run_sql_query",
                    "args": {"sql": "SELECT name_ar, price FROM products ORDER BY price DESC", "chart_type": "bar"},
                }],
            )
        return AIMessage(content="أعلى منتج سعراً هو لابتوب ديل بسعر 25,000 ج.م.")


def test_erp_agent_offline_returns_clear_message(monkeypatch):
    monkeypatch.setattr("backend.agent.erp_agent.get_llm", lambda streaming=False: None)
    agent = build_erp_agent()
    res = agent.invoke({
        "messages": [HumanMessage(content="إيه أكتر منتج بيتباع؟")],
        "tenant_id": "tenant-a",
        "session_id": "sess_test_offline",
    })
    assert res["messages"][-1].content == AI_OFFLINE_MESSAGE
    assert res["tool_result"]["error"] == "llm_offline"


def test_erp_agent_tool_calling_and_self_correction(monkeypatch):
    eng = _make_test_sqlite_engine()
    stub_llm = _StubToolCallingLLM()
    monkeypatch.setattr("backend.agent.erp_agent.get_llm", lambda streaming=False: stub_llm)
    monkeypatch.setattr(
        "backend.agent.tools.langchain_tools.execute_live_sql",
        lambda sql, tenant_id, db_engine=None: execute_live_sql(sql, tenant_id, db_engine=eng),
    )

    agent = build_erp_agent()
    res = agent.invoke({
        "messages": [HumanMessage(content="إيه أغلى المنتجات في المتجر؟")],
        "tenant_id": "tenant-a",
        "session_id": "sess_test_live",
    })
    assert stub_llm.calls == 3
    assert "لابتوب ديل" in res["messages"][-1].content
    assert res["card_type"] == "analytics_dashboard"
    assert res["tool_result"]["row_count"] == 2
