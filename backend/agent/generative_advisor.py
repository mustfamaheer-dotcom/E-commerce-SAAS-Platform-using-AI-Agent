# backend/agent/generative_advisor.py
"""Live LLM business advisor grounded strictly in real database metrics."""
import logging
from typing import Any, Dict, List, Optional
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from backend.agent.llm_client import extract_llm_text, get_llm

logger = logging.getLogger(__name__)

AI_OFFLINE_MESSAGE = (
    "⚠️ **خدمة الذكاء الاصطناعي غير متصلة حالياً.**\n"
    "يرجى التأكد من تفعيل مفتاح Gemini (`GEMINI_API_KEY`) أو تشغيل خادم النموذج المحلي (`LOCAL_LLM_URL`) ثم المحاولة مرة أخرى."
)


def generate_dynamic_advisor_reply(
    query: str,
    metrics: Dict[str, Any],
    domain: str = "analytics",
    history: Optional[List[Any]] = None,
) -> Dict[str, Any]:
    """
    Generates a context-aware AI advisory response grounded in live DB metrics.
    Returns an explicit offline notice if no LLM provider is connected (never fabricates numbers).
    """
    llm = get_llm()
    if not llm:
        return {"reply": AI_OFFLINE_MESSAGE, "is_llm": False, "error": "llm_offline"}

    total_rev = float(metrics.get("totalRevenue") or 0.0)
    total_orders = int(metrics.get("totalOrders") or 0)
    aov = float(metrics.get("averageOrderValue") or (round(total_rev / total_orders, 2) if total_orders > 0 else 0.0))
    inventory_val = float(metrics.get("inventoryValue") or 0.0)
    total_products = int(metrics.get("totalProducts") or 0)
    top_products = metrics.get("topProducts") or []
    top_prod_name = (
        top_products[0].get("name") or top_products[0].get("name_ar")
        if top_products
        else "غير محدد"
    )

    domain_roles = {
        "analytics": "أنت محلل بيانات ومستشار نمو للمتاجر الإلكترونية في منصة TechZone.",
        "erp": "أنت مدير عمليات ERP ذكي ومستشار تجاري في منصة TechZone.",
        "studio": "أنت مصمم واجهات متاجر إلكترونية (UI/UX) وخبير تحسين معدل التحويل.",
    }
    role_desc = domain_roles.get(domain, domain_roles["analytics"])

    prompt = (
        f"{role_desc}\n\n"
        f"بيانات المتجر الفعلية من قاعدة البيانات:\n"
        f"- إجمالي الإيرادات: {total_rev:,.2f} ج.م\n"
        f"- عدد الطلبات: {total_orders:,}\n"
        f"- متوسط قيمة الطلب (AOV): {aov:,.2f} ج.م\n"
        f"- قيمة المخزون: {inventory_val:,.2f} ج.م ({total_products} منتج)\n"
        f"- المنتج الأعلى: {top_prod_name}\n\n"
        f"أجب بالعامية المصرية المهنية أو العربية الواضحة بناءً على الأرقام الفعلية فقط. لا تخترع أي أرقام غير موجودة."
    )

    messages: List[Any] = [SystemMessage(content=prompt)]
    if history:
        for h in history[-6:]:
            if isinstance(h, (HumanMessage, AIMessage)):
                messages.append(h)
            elif isinstance(h, dict) and "content" in h:
                role = h.get("role", "user")
                messages.append(
                    HumanMessage(content=h["content"]) if role == "user" else AIMessage(content=h["content"])
                )
    messages.append(HumanMessage(content=query.strip()))

    try:
        response = llm.invoke(messages)
        content = extract_llm_text(response)
        if content:
            return {
                "reply": content,
                "model": getattr(llm, "model_name", getattr(llm, "model", "LLM")),
                "is_llm": True,
            }
        return {"reply": AI_OFFLINE_MESSAGE, "is_llm": False, "error": "empty_response"}
    except Exception as exc:
        logger.warning(f"LLM advisor call failed: {exc}")
        return {"reply": AI_OFFLINE_MESSAGE, "is_llm": False, "error": str(exc)}
