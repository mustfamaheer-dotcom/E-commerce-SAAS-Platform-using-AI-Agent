# backend/tests/test_category_vs_product_agent.py
"""Tests category vs product tool-calling behavior in the LangGraph ERP agent."""
from langchain_core.messages import AIMessage, HumanMessage
from backend.agent.erp_agent import build_erp_agent


class _CategoryProductStubLLM:
    def __init__(self, mode: str):
        self.mode = mode
        self.calls = 0

    def bind_tools(self, tools):
        return self

    def invoke(self, messages):
        self.calls += 1
        if self.mode == "clarify_category":
            return AIMessage(content="من فضلك حدد اسم القسم الجديد الذي تريد إضافته.")
        if self.mode == "clarify_product":
            return AIMessage(content="من فضلك اذكر اسم المنتج وسعره لإضافته.")
        if self.mode == "add_category":
            if self.calls == 1:
                return AIMessage(
                    content="",
                    tool_calls=[{
                        "id": "call_cat_add",
                        "name": "add_category",
                        "args": {"name_ar": "أجهزة منزلية ذكية"},
                    }],
                )
            return AIMessage(content="تم إضافة قسم أجهزة منزلية ذكية بنجاح.")
        if self.mode == "list_categories":
            if self.calls == 1:
                return AIMessage(
                    content="",
                    tool_calls=[{"id": "call_cat_list", "name": "list_categories", "args": {}}],
                )
            return AIMessage(content="إليك قائمة الأقسام المتاحة في المتجر.")
        return AIMessage(content="تم.")


def test_bare_add_category_clarifies_without_tool_call(monkeypatch):
    stub = _CategoryProductStubLLM("clarify_category")
    monkeypatch.setattr("backend.agent.erp_agent.get_llm", lambda streaming=False: stub)
    agent = build_erp_agent()
    res = agent.invoke({
        "messages": [HumanMessage(content="عايز اضيف قسم جديد")],
        "tenant_id": "tenant-moustafa-tech",
        "session_id": "test-cat-1",
    })
    assert stub.calls == 1
    assert "اسم القسم" in res["messages"][-1].content


def test_add_specific_category_calls_add_category_tool(monkeypatch):
    stub = _CategoryProductStubLLM("add_category")
    monkeypatch.setattr("backend.agent.erp_agent.get_llm", lambda streaming=False: stub)
    agent = build_erp_agent()
    res = agent.invoke({
        "messages": [HumanMessage(content="اضف قسم أجهزة منزلية ذكية")],
        "tenant_id": "tenant-moustafa-tech",
        "session_id": "test-cat-3",
    })
    assert stub.calls == 2
    assert res["card_type"] == "category_card"
    assert "أجهزة منزلية ذكية" in res["messages"][-1].content


def test_list_categories_calls_list_categories_tool(monkeypatch):
    stub = _CategoryProductStubLLM("list_categories")
    monkeypatch.setattr("backend.agent.erp_agent.get_llm", lambda streaming=False: stub)
    agent = build_erp_agent()
    res = agent.invoke({
        "messages": [HumanMessage(content="اعرض الاقسام")],
        "tenant_id": "tenant-moustafa-tech",
        "session_id": "test-cat-4",
    })
    assert stub.calls == 2
    assert res["card_type"] == "categories_list_card"


def test_bare_add_product_clarifies_price(monkeypatch):
    stub = _CategoryProductStubLLM("clarify_product")
    monkeypatch.setattr("backend.agent.erp_agent.get_llm", lambda streaming=False: stub)
    agent = build_erp_agent()
    res = agent.invoke({
        "messages": [HumanMessage(content="عايز اضيف منتج جديد")],
        "tenant_id": "tenant-moustafa-tech",
        "session_id": "test-prod-1",
    })
    assert stub.calls == 1
    assert "سعر" in res["messages"][-1].content
