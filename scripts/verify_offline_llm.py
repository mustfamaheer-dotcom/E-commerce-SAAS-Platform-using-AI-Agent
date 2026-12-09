#!/usr/bin/env python3
"""
Offline LLM verification script.

Checks:
  1. Ollama server + local model availability.
  2. LLM client provider resolution (offline-first).
  3. Real SQL generation from Egyptian-Arabic questions.
  4. Full Text-to-SQL graph execution end-to-end.

Usage:
  .venv\\Scripts\\python.exe scripts\\verify_offline_llm.py
"""
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8")

from backend import config
from backend.agent.llm_client import get_llm, get_llm_status, extract_llm_text


def line(title: str) -> None:
    print("\n" + "=" * 78)
    print(title)
    print("=" * 78)


def main() -> int:
    line("1) LLM STATUS")
    status = get_llm_status()
    for k, v in status.items():
        print(f"  {k:14}: {v}")

    line("2) LOCAL MODEL DIRECT CALL")
    llm = get_llm()
    if llm is None:
        print("  ❌ No LLM available. Start Ollama and pull the model:")
        print("     ollama serve")
        print(f"     ollama pull {config.LOCAL_LLM_MODEL}")
        return 1

    t0 = time.time()
    resp = llm.invoke([{"role": "user", "content": "اكتب جملة واحدة تقول فيها إن الموديل شغال أوفلاين."}])
    print(f"  ✅ Model: {getattr(llm, 'model_name', getattr(llm, 'model', 'unknown'))}")
    print(f"  ⏱  Latency: {time.time() - t0:.2f}s")
    print(f"  💬 Reply: {extract_llm_text(resp)[:300]}")

    line("3) TEXT-TO-SQL (LLM-FIRST)")
    from apps.agent.tools.llm_sql_generator import generate_sql_with_explanation

    questions = [
        "أعلى 5 منتجات ربحية في القاهرة",
        "مبيعات آخر 30 يوم",
        "أرباح الأقسام",
    ]
    for q in questions:
        t0 = time.time()
        out = generate_sql_with_explanation(q, tenant_id="tenant-demo-01")
        print(f"\n  ❓ {q}")
        print(f"  🧠 engine: {out['engine']} ({out['model']})  ⏱ {time.time() - t0:.2f}s")
        print(f"  🧾 SQL: {out['sql']}")

    line("4) FULL TEXT-TO-SQL GRAPH")
    from langchain_core.messages import HumanMessage
    from apps.agent.graphs.text_to_sql_graph import text_to_sql_graph

    state = {
        "messages": [HumanMessage(content="أعلى 5 منتجات ربحية في القاهرة")],
        "tenant_id": "tenant-demo-01",
    }
    t0 = time.time()
    result = text_to_sql_graph.invoke(
        state,
        config={"configurable": {"thread_id": "offline-verify-1"}},
    )
    print(f"  ⏱ {time.time() - t0:.2f}s")
    print(f"  🧾 SQL: {result.get('sanitized_sql')}")
    print(f"  📊 rows: {(result.get('query_result') or {}).get('row_count')}")
    print(f"  💬 {result['messages'][-1].content[:300]}")

    line("DONE ✅")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
