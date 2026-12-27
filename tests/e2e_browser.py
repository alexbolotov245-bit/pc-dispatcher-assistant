"""Read-only layout check against a running local instance."""
import os
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    browser = p.chromium.launch(channel="msedge")
    page = browser.new_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(os.getenv("DISPATCHER_URL", "http://localhost:18090"))
    page.locator("main:not([inert])").wait_for()
    assert page.locator("#demo").count() == 0
    assert page.locator("#resume").count() == 0
    buttons = page.locator(".messagePanel .actions button").all_text_contents()
    assert buttons[:4] == [
        "☎ Обзвонить отмеченных", "Продолжить дозвон",
        "Повторить выбранным", "Остановить обзвон",
    ]
    assert "без телефонных звонков" in page.locator(".mode").inner_text()
    if page.locator("#realtimeOption").is_visible():
        assert page.locator("#realtimeConsent").is_checked()
    assert not errors, errors
    browser.close()
print("Browser layout: actions, Cedar default and simulation label OK")

