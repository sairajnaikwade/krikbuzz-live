"""Read-only checks on a deployment. Makes one Ask request."""

import sys
import time
import httpx

url = sys.argv[1].rstrip("/")
with httpx.Client(base_url=url, timeout=15, trust_env=False) as client:
    assert client.get("/api/health").json() == {"status": "ok"}
    base = "/api/matches/demo"
    first = client.get(base + "/snapshot").json()
    assert first["configured"], "AI_KEY or AI_MODEL missing"
    cursor = first["balls"][-1]["seq"]
    for _ in range(8):
        time.sleep(3)
        recent = client.get(base + "/balls", params={"since": cursor}).json()["balls"]
        if any(b["ai"] for b in recent):
            print(
                "Live generated commentary:",
                next(b["commentary"] for b in recent if b["ai"]),
            )
            break
    else:
        raise RuntimeError(
            "No new model-generated commentary. Check key, quota, model and logs."
        )
    result = client.post(
        base + "/ask", json={"question": "Who is the top scorer?"}
    ).json()
    assert "Top of this innings" in result["answer"], result
    assert (
        result.get("source") == "model"
    ), "Ask used local fallback rather than the model"
    print(result)
    print(
        "Score, commentary and Q&A response passed. Check moderation separately with a fan login."
    )
