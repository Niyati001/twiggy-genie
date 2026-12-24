import asyncio
import json
import time
from pathlib import Path
import httpx

BASE_URL = "https://twiggy-genie-niya.vercel.app"  # Swap to your live URL before final submission
INTENTS_FILE = Path(__file__).resolve().parent.parent / "data" / "intents.json"
OUT_JSON = Path(__file__).resolve().parent / "eval_results.json"
OUT_MD = Path(__file__).resolve().parent / "eval_report.md"


async def run_single_intent(client: httpx.AsyncClient, idx: int, intent: dict) -> dict:
    profile = intent.get("profile", {
        "diet": intent.get("diet", "veg"),
        "allergens": intent.get("allergens", []),
        "city": intent.get("city", "Bengaluru"),
        "budget": intent.get("budget", 500),
    })

    # 1. Create isolated eval user via required contract
    tok_resp = await client.post(f"{BASE_URL}/api/eval/token", json=profile)
    tok_resp.raise_for_status()
    token = tok_resp.json()["token"]

    prompt = intent.get("query") or intent.get("prompt") or intent.get("message", "")
    start = time.perf_counter()

    # 2. Send intent to Genie agent endpoint (expects JSON summary when stream=false)
    chat_resp = await client.post(
        f"{BASE_URL}/api/chat",
        headers={"Authorization": f"Bearer {token}"},
        json={"message": prompt, "stream": False},
        timeout=60.0,
    )
    latency_ms = round((time.perf_counter() - start) * 1000)

    if chat_resp.status_code != 200:
        return {
            "id": intent.get("id", f"I{idx:02d}"),
            "prompt": prompt,
            "passed": False,
            "violation": False,
            "tool_calls": 0,
            "latency_ms": latency_ms,
            "cost_usd": 0.0,
            "error": f"HTTP {chat_resp.status_code}",
        }

    data = chat_resp.json()
    reply_text = data.get("reply", "").lower()
    tool_trace = data.get("tool_calls", [])
    violations = data.get("constraint_violations", [])

    # Simple outcome check against expected behavior if provided
    expected_keywords = [k.lower() for k in intent.get("expected_keywords", [])]
    passed = (len(violations) == 0) and (
        all(k in reply_text for k in expected_keywords) if expected_keywords else bool(reply_text)
    )

    return {
        "id": intent.get("id", f"I{idx:02d}"),
        "prompt": prompt,
        "diet": profile.get("diet"),
        "allergens": profile.get("allergens"),
        "passed": passed,
        "violation": len(violations) > 0,
        "violations_detail": violations,
        "tool_calls": len(tool_trace),
        "latency_ms": latency_ms,
        "cost_usd": float(data.get("estimated_cost_usd", 0.0005)),
    }


async def main(limit: int = 30):
    intents = json.loads(INTENTS_FILE.read_text(encoding="utf-8"))[:limit]
    async with httpx.AsyncClient() as client:
        results = []
        for idx, intent in enumerate(intents, 1):
            res = await run_single_intent(client, idx, intent)
            results.append(res)
            status = "PASS" if res["passed"] else "FAIL"
            print(f"[{status}] {res['id']} | tools={res['tool_calls']} | {res['latency_ms']}ms | {res['prompt'][:55]}")

    n = len(results)
    pass_rate = round(100 * sum(r["passed"] for r in results) / max(n, 1), 1)
    violation_rate = round(100 * sum(r["violation"] for r in results) / max(n, 1), 1)
    avg_tools = round(sum(r["tool_calls"] for r in results) / max(n, 1), 2)
    avg_latency = round(sum(r["latency_ms"] for r in results) / max(n, 1))
    total_cost = round(sum(r["cost_usd"] for r in results), 4)

    summary = {
        "total_intents": n,
        "task_success_pct": pass_rate,
        "constraint_violation_pct": violation_rate,
        "avg_tool_calls": avg_tools,
        "avg_latency_ms": avg_latency,
        "total_cost_usd": total_cost,
        "results": results,
    }
    OUT_JSON.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    md = f"""## Eval Results ({n} Sample Intents)

| Metric | Value |
| :--- | :--- |
| **Task Success Rate** | **{pass_rate}%** |
| **Constraint Violation Rate** | **{violation_rate}%** |
| **Avg Tool Calls / Intent** | {avg_tools} |
| **Avg Latency** | {avg_latency} ms |
| **Total Estimated Cost** | ${total_cost} |
"""
    OUT_MD.write_text(md, encoding="utf-8")
    print("\n" + md)


if __name__ == "__main__":
    asyncio.run(main(limit=30))