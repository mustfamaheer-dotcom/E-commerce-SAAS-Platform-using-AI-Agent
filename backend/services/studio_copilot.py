# backend/services/studio_copilot.py
"""Real LLM-powered Design & Theme Copilot for E-Commerce Studio."""
import json
import logging
import re
from typing import Any, Dict, List, Optional
from langchain_core.messages import HumanMessage, SystemMessage
from sqlalchemy.orm import Session

from backend.agent.generative_advisor import AI_OFFLINE_MESSAGE
from backend.agent.llm_client import extract_llm_text, get_llm
from backend.models import StoreSettings, Tenant, ThemeConfig

logger = logging.getLogger(__name__)


def process_studio_copilot_chat(
    message: str,
    tenant_id: str,
    current_theme: Optional[Dict[str, Any]],
    history: Optional[List[Dict[str, Any]]],
    db: Session,
) -> Dict[str, Any]:
    """
    Uses a real LLM to understand merchant design/layout/copy requests in Egyptian Arabic or English
    and returns structured UI modifications + a genuine conversational reply.
    Returns AI_OFFLINE_MESSAGE if no LLM provider is connected (never fabricates a canned reply).
    """
    settings = db.query(StoreSettings).filter_by(tenant_id=tenant_id).first()
    store_name = settings.display_name if settings and settings.display_name else "المتجر الذكي"
    curr_theme = current_theme or {}

    llm = get_llm()
    if not llm:
        return {
            "status": "offline",
            "reply": AI_OFFLINE_MESSAGE,
            "modifications": {},
            "is_llm": False,
        }

    query = message.strip()
    system_prompt = (
        f"أنت كبير مصممي واجهات المتاجر الإلكترونية (Lead E-Commerce UI/UX Designer) لمتجر '{store_name}'.\n"
        "المطلوب: فهم طلب التاجر بدقة بالعامية المصرية أو الإنجليزية، وتحديد التعديلات المطلوبة في الواجهة والرد عليه بشكل طبيعي وذكي.\n"
        "مهم جداً:\n"
        "- إذا طلب تغيير مكان أزرار التنقل (فوق/أعلى -> 'top'، في الجنب/جانبي/سايدبار -> 'side') عدّل `nav_position`.\n"
        "- إذا طلب إظهار أو إخفاء شريط الإعلانات أو شارات الثقة عدّل `show_announcement` أو `show_trust_badges`.\n"
        "- إذا طلب أمراً غير واضح أو خارج إمكانيات الاستوديو، اسأله بوضوح أو اشرح ما يمكنك تعديله دون اختراع تعديلات لم يطلبها.\n\n"
        "أرجع JSON صالح فقط (بدون markdown ```json) بالهيكل التالي:\n"
        "{\n"
        '  "reply": "رد طبيعي ومباشر بالعامية المصرية يوضح ما تم تعديله فعلاً أو يسأل للتوضيح",\n'
        '  "modifications": {\n'
        '    "nav_position": "top أو side أو null",\n'
        '    "primary_color": "#HEX أو null",\n'
        '    "secondary_color": "#HEX أو null",\n'
        '    "accent_color": "#HEX أو null",\n'
        '    "font_family": "Cairo أو Tajawal أو IBM Plex Sans Arabic أو Readex Pro أو Almarai أو null",\n'
        '    "hero_title": "عنوان البانر أو null",\n'
        '    "hero_subtitle": "وصف البانر أو null",\n'
        '    "cta_text": "نص زر الشراء أو null",\n'
        '    "announcement_text": "نص شريط الإعلانات أو null",\n'
        '    "show_announcement": "true أو false أو null",\n'
        '    "show_trust_badges": "true أو false أو null",\n'
        '    "free_shipping_threshold": "رقم أو null",\n'
        '    "shipping_rate": "رقم أو null",\n'
        '    "banner_style": "gradient أو dark أو mesh أو null",\n'
        '    "product_columns": "2 أو 3 أو 4 أو null",\n'
        '    "custom_css": "كود CSS إضافي مخصص لأي تعديل شكلي متقدم يطلبه التاجر أو null"\n'
        "  }\n"
        "}"
    )

    history_text = ""
    if history:
        for h in history[-6:]:
            snd = "التاجر" if h.get("sender") == "user" else "المصمم"
            history_text += f"{snd}: {h.get('text', '')}\n"

    user_prompt = (
        f"الحالة الحالية للواجهة:\n"
        f"- موضع التنقل (nav_position): {curr_theme.get('nav_position', 'top')}\n"
        f"- اللون الأساسي: {curr_theme.get('primary_color', '#0ea5e9')}\n"
        f"- الخط: {curr_theme.get('font_family', 'Cairo')}\n"
        f"- العنوان الحالي: {curr_theme.get('hero_title', '')}\n\n"
        f"المحادثة السابقة:\n{history_text}\n"
        f"طلب التاجر: '{query}'\n\n"
        "أخرج JSON فقط:"
    )

    mods: Dict[str, Any] = {}
    try:
        resp = llm.invoke([SystemMessage(content=system_prompt), HumanMessage(content=user_prompt)])
        raw_text = extract_llm_text(resp).strip()
        if "```" in raw_text:
            m = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", raw_text)
            if m:
                raw_text = m.group(1).strip()
        parsed = json.loads(raw_text)
        reply = parsed.get("reply") or "تم تطبيق التعديلات المطلوبة."
        llm_mods = parsed.get("modifications") or {}
        for k, v in llm_mods.items():
            if v is not None and v != "null":
                mods[k] = v
    except Exception as exc:
        logger.warning(f"Studio LLM inference failed: {exc}")
        return {
            "status": "error",
            "reply": AI_OFFLINE_MESSAGE,
            "modifications": {},
            "is_llm": False,
        }

    # Persist theme/layout updates to DB
    if mods:
        t_cfg = db.query(ThemeConfig).filter_by(tenant_id=tenant_id).first()
        if not t_cfg:
            t_cfg = ThemeConfig(tenant_id=tenant_id)
            db.add(t_cfg)
        if mods.get("primary_color"):
            t_cfg.primary_color = mods["primary_color"]
        if mods.get("secondary_color"):
            t_cfg.secondary_color = mods["secondary_color"]
        if mods.get("accent_color"):
            t_cfg.accent_color = mods["accent_color"]
        if mods.get("font_family"):
            t_cfg.font_family = mods["font_family"]

        tenant_obj = db.query(Tenant).filter_by(id=tenant_id).first()
        if tenant_obj:
            t_data = dict(tenant_obj.theme_config or {})
            for src_k, dst_k in [
                ("primary_color", "primaryColor"),
                ("secondary_color", "secondaryColor"),
                ("accent_color", "accentColor"),
                ("font_family", "fontFamily"),
                ("nav_position", "navPosition"),
                ("hero_title", "heroTitle"),
                ("hero_subtitle", "heroSubtitle"),
                ("cta_text", "ctaText"),
                ("announcement_text", "announcementText"),
                ("show_announcement", "showAnnouncement"),
                ("show_trust_badges", "showTrustBadges"),
                ("banner_style", "bannerStyle"),
                ("product_columns", "productColumns"),
                ("custom_css", "customCss"),
            ]:
                if src_k in mods and mods[src_k] is not None:
                    t_data[dst_k] = mods[src_k]
            tenant_obj.theme_config = t_data

        db.commit()

    return {
        "status": "success",
        "reply": reply,
        "modifications": mods,
        "is_llm": True,
    }
