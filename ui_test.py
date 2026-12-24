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
        page.emulate_media(reduced_motion="reduce")
        page.locator("#account").press("Enter")
        page.wait_for_selector("dialog")
        page.keyboard.press("Escape")
        assert page.locator("#account").evaluate("el => el === document.activeElement")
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
        for width in (320, 360, 375, 390, 412, 480, 540, 768, 1280):
            page.set_viewport_size({"width": width, "height": 740})
            assert page.evaluate("""() => {
                const brand = document.querySelector('.wordmark').getBoundingClientRect();
                const status = document.querySelector('#status').getBoundingClientRect();
                const account = document.querySelector('#account').getBoundingClientRect();
                return brand.right <= status.left && account.right <= innerWidth;
            }"""), width
        page.set_viewport_size({"width": 320, "height": 740})
        for target in ("chatSection", "predictSection", "analytics", "feedSection", "card"):
            button = page.locator(f'[data-jump="{target}"]')
            button.press("Enter")
            assert button.get_attribute("aria-current") == "location"
            page.wait_for_function("""target => {
                const active = document.activeElement;
                if (active.dataset.tab !== target && !active.closest('#' + target)) return false;
                const box = active.getBoundingClientRect();
                const bar = document.querySelector('#miniScore');
                return box.top >= bar.getBoundingClientRect().bottom &&
                    box.bottom <= document.querySelector('.bottom-nav').getBoundingClientRect().top;
            }""", arg=target, timeout=3000)
            if target == "feedSection":
                page.locator("#feed").focus()
                assert page.locator("#feed").evaluate("el => el === document.activeElement")
                page.locator('[data-filter="wickets"]').press("Enter")
                assert page.locator('[data-filter="wickets"]').get_attribute("aria-pressed") == "true"
        page.wait_for_selector("#card table")
        page.evaluate("navigator.serviceWorker.ready")
        page.context.set_offline(True)
        page.reload()
        page.get_by_text("Offline · Saved score").wait_for(timeout=4000)
        assert page.inner_text("#score") != "–/–"
        assert page.locator("#account").evaluate("el => el.getBoundingClientRect().right <= innerWidth")
        page.click('[data-jump="card"]')
        page.wait_for_selector("#card table", timeout=4000)
        assert not errors, errors
        print("Browser smoke test and offline reload passed")
        browser.close()
    finally:
        server.terminate()
        server.wait()
