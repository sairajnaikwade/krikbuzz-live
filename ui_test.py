"""Smoke test on a disposable local database. Requires Playwright + Chromium."""

import os
import secrets
import tempfile
import time
import subprocess
import sys
import httpx
from playwright.sync_api import sync_playwright

origin = "http://127.0.0.1:8031"
with tempfile.TemporaryDirectory() as tmp, sync_playwright() as p:
    env = dict(os.environ, DB_PATH=tmp + "/test.sqlite", AI_KEY="", ADMIN_EMAIL="", KRIK_POSTGRES_URL="", REQUIRE_POSTGRES="0", KRIK_REDIS_URL="", PUSH_PRIVATE_KEY="")
    server = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "server:app",
            "--port",
            "8031",
            "--log-level",
            "warning",
        ],
        env=env,
    )
    try:
        for attempt in range(50):
            assert server.poll() is None
            try:
                if httpx.get(origin + "/api/health", trust_env=False).is_success:
                    break
            except httpx.ConnectError:
                time.sleep(0.1)
        browser = p.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        errors = []
        page.on("pageerror", lambda error: errors.append(error))
        page.goto(origin)
        page.wait_for_selector(".live", timeout=6000)
        for width in (1280, 768, 480, 390, 320, 375):
            page.set_viewport_size({"width": width, "height": 840})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            assert page.locator(".tab-nav").evaluate("el => el.scrollWidth <= el.clientWidth"), width
        page.click("#account")
        page.click("#switch")
        page.fill("[name=name]", "Fan")
        page.fill("[type=email]", "test@example.org")
        page.fill("[type=password]", secrets.token_urlsafe())
        page.click("#submit")
        page.wait_for_selector("dialog", state="hidden", timeout=4000)
        page.click("#choices button")
        page.wait_for_selector(".chosen", timeout=4000)
        page.click("#suggest button")
        page.get_by_text("Top of this innings", exact=False).wait_for(timeout=4000)
        page.fill("#chat input", "Good shot")
        page.click("#chat button")
        page.wait_for_selector("#messages b")
        page.click("nav button:nth-child(2)")
        page.wait_for_selector("#card table")
        page.evaluate("navigator.serviceWorker.ready")
        page.context.set_offline(True)
        page.reload()
        page.get_by_text("Offline · Saved score").wait_for(timeout=4000)
        assert page.inner_text("#score") != "–/–"
        assert not errors, errors
        print("Browser smoke test and offline reload passed")
        browser.close()
    finally:
        server.terminate()
        server.wait()
