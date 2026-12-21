"""Probe configured chat completions model(s) with tiny, non-private test data.

Run locally with the application stopped. Never prints the API key or response body.
"""

import sys

import httpx
from dotenv import load_dotenv

load_dotenv()
import ai


def main():
    if not ai.KEY or not ai.MODEL:
        print("Set AI_KEY and AI_MODEL in .env.")
        return 1

    configured = ai.MODEL
    candidates = [configured]
    if ai.URL.rstrip("/") == "https://integrate.api.nvidia.com/v1/chat/completions":
        candidates.extend(
            [
                "nvidia/nemotron-3.5-super-vl-120b-a12b",
                "nvidia/nemotron-3-super-120b-a12b",
            ]
        )

    # The running app and this diagnostic use the same endpoint and payload.
    with httpx.Client(timeout=15, trust_env=False) as client:
        for model in dict.fromkeys(candidates):
            try:
                response = client.post(
                    ai.URL,
                    headers={"Authorization": "Bearer " + ai.KEY},
                    json=ai.payload("Reply with exactly OK.", {"test": "ping"}, model),
                )
                print(f"{model}: HTTP {response.status_code}")
                if response.status_code in (401, 403, 429):
                    print("Check credentials, access or quota before retrying.")
                    return 1
                if response.is_success:
                    content = response.json()["choices"][0]["message"]["content"]
                    if isinstance(content, str) and content.strip() == "OK":
                        print(f"PASS. Set AI_MODEL={model} in .env and restart.")
                        return 0
                    print(
                        "Model responded, but did not return the required short label."
                    )
            except (
                httpx.HTTPError,
                ValueError,
                KeyError,
                IndexError,
                TypeError,
            ) as exc:
                print(f"{model}: {type(exc).__name__}")
    print("No tested model returned the expected label.")
    print(
        "Check provider availability or configure an alternative compatible provider."
    )
    return 1


if __name__ == "__main__":
    sys.exit(main())
