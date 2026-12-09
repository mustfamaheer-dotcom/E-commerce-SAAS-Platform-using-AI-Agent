# backend/agent/erp_agent.py
"""Autonomous LangGraph Tool-Calling ERP + Text-to-SQL AI Agent."""
import json
import logging
from typing import Any, Dict, List, Optional
from typing_extensions import Annotated, TypedDict

from langchain_core.messages import AIMessage, SystemMessage, ToolMessage
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import AnyMessage, add_messages
from langgraph.prebuilt import tools_condition

from backend.agent.generative_advisor import AI_OFFLINE_MESSAGE
from backend.agent.llm_client import get_llm
from backend.agent.tools.langchain_tools import build_tenant_tools
from backend.agent.tools.sql_tool import get_live_schema_context
from backend.db.database import SessionLocal
from backend.models import Tenant

logger = logging.getLogger(__name__)


class ErpAgentState(TypedDict):
    messages: Annotated[List[AnyMessage], add_messages]
    tenant_id: str
    session_id: str
    intent: Optional[str]
    tool_result: Optional[Dict[str, Any]]
    card_type: Optional[str]


def _get_store_context(tenant_id: str) -> Dict[str, str]:
    db = SessionLocal()
    try:
        tenant = db.query(Tenant).filter_by(id=tenant_id).first()
        if tenant:
            return {
                "name": tenant.name or "TechZone Store",
                "currency": tenant.currency or "EGP",
            }
    except Exception as exc:
        logger.debug(f"Could not fetch tenant context for {tenant_id}: {exc}")
    finally:
        db.close()
    return {"name": "TechZone Store", "currency": "EGP"}


def _build_system_prompt(tenant_id: str) -> str:
    store = _get_store_context(tenant_id)
    try:
        schema_text = get_live_schema_context()
    except Exception:
        schema_text = "Tables: products, categories, orders, customers, coupons"

    return (
        f"أنت المساعد الذكي لنظام إدارة المتجر الإلكتروني (ERP & Analytics AI Agent) لمتجر '{store['name']}' (العملة: {store['currency']}).\n"
        "قواعد العمل الأساسية:\n"
        "1. افهم نية المستخدم بدقة سواء كتب بالعامية المصرية أو العربية الفصحى أو الإنجليزية، ورد بنفس لغته بأسلوب واضح ومباشر.\n"
        "2. استخدم الأدوات المتاحة دائماً للوصول للبيانات الحقيقية أو تنفيذ العمليات — لا تخمن أو تخترع أي أرقام أو أسماء منتجات غير موجودة.\n"
        "3. لأي سؤال تحليلي أو إحصائي (مبيعات، أرباح، أكثر المنتجات مبيعاً، طلبات، عملاء، مقارنات)، استخدم أداة `run_sql_query` بكتابة استعلام SELECT صحيح متوافق مع الـ Schema.\n"
        "4. إذا رجعت أداة `run_sql_query` خطأً في الـ SQL، اقرأ رسالة الخطأ وأعد صياغة الاستعلام وجرب مرة أخرى (حتى 3 محاولات).\n"
        "5. إذا طلب المستخدم إجراء تعديل (مثل إضافة منتج أو تصنيف أو كوبون) وكانت البيانات الأساسية ناقصة (مثل الاسم أو السعر)، اسأله بوضوح عن البيانات الناقصة قبل استدعاء أداة الإضافة.\n"
        "6. لا تكتب جملة `WHERE tenant_id` بطريقة تخالف المستأجر الحالي؛ النظام يفرض عزل المستأجر تلقائياً.\n\n"
        f"Live Database Schema:\n{schema_text}"
    )


def _extract_tool_payload(content: Any) -> Optional[Dict[str, Any]]:
    if isinstance(content, dict):
        return content
    if isinstance(content, str):
        try:
            parsed = json.loads(content)
            if isinstance(parsed, dict):
                return parsed
        except Exception:
            try:
                import ast
                parsed = ast.literal_eval(content)
                if isinstance(parsed, dict):
                    return parsed
            except Exception:
                return None
    return None


def agent_node(state: ErpAgentState) -> Dict[str, Any]:
    tenant_id = state.get("tenant_id", "tenant-moustafa-tech")
    llm = get_llm(streaming=True) or get_llm()
    if llm is None:
        return {
            "messages": [AIMessage(content=AI_OFFLINE_MESSAGE)],
            "card_type": "text_card",
            "tool_result": {"status": "offline", "error": "llm_offline"},
        }

    tools = build_tenant_tools(tenant_id=tenant_id)
    bound_llm = llm.bind_tools(tools)
    sys_msg = SystemMessage(content=_build_system_prompt(tenant_id))
    messages = [sys_msg] + list(state.get("messages", []))

    try:
        response = bound_llm.invoke(messages)
        return {"messages": [response]}
    except Exception as exc:
        logger.warning(f"LLM invocation failed in agent_node: {exc}")
        return {
            "messages": [AIMessage(content=AI_OFFLINE_MESSAGE)],
            "card_type": "text_card",
            "tool_result": {"status": "error", "error": str(exc)},
        }


def tools_node(state: ErpAgentState) -> Dict[str, Any]:
    tenant_id = state.get("tenant_id", "tenant-moustafa-tech")
    tools_map = {t.name: t for t in build_tenant_tools(tenant_id=tenant_id)}
    messages = state.get("messages", [])
    last_msg = messages[-1] if messages else None
    tool_calls = getattr(last_msg, "tool_calls", None) or []

    card_type = state.get("card_type")
    tool_result = state.get("tool_result")
    tool_messages: List[ToolMessage] = []

    for tc in tool_calls:
        name = tc.get("name", "")
        args = tc.get("args") or {}
        call_id = tc.get("id", "")
        tool_fn = tools_map.get(name)
        if tool_fn is None:
            res: Any = {"status": "error", "error": f"Unknown tool: {name}"}
        else:
            try:
                res = tool_fn.invoke(args)
            except Exception as exc:
                res = {"status": "error", "error": str(exc)}

        if isinstance(res, dict):
            genui = res.pop("_genui", None)
            if isinstance(genui, dict):
                card_type = genui.get("card_type") or card_type
                payload = genui.get("payload")
                tool_result = dict(payload) if isinstance(payload, dict) else dict(res)
            elif res.get("status") == "success":
                tool_result = dict(res)

        content_str = json.dumps(res, ensure_ascii=False, default=str) if not isinstance(res, str) else res
        tool_messages.append(ToolMessage(content=content_str, tool_call_id=call_id, name=name))

    return {
        "messages": tool_messages,
        "card_type": card_type,
        "tool_result": tool_result,
    }


def build_erp_agent():
    builder = StateGraph(ErpAgentState)
    builder.add_node("agent", agent_node)
    builder.add_node("tools", tools_node)

    builder.add_edge(START, "agent")
    builder.add_conditional_edges("agent", tools_condition, {"tools": "tools", END: END})
    builder.add_edge("tools", "agent")

    return builder.compile()


_erp_agent = None


def get_erp_agent():
    global _erp_agent
    if _erp_agent is None:
        _erp_agent = build_erp_agent()
    return _erp_agent
