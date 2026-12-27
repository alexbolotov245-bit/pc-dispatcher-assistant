"""Operator login and recipient entry, with an isolated local database."""
import os
import socket
import subprocess
import sys
import time
import urllib.request

import pytest


@pytest.mark.parametrize("phone_mode", [False, True])
def test_operator_login_and_add(tmp_path, phone_mode):
    playwright = pytest.importorskip("playwright.sync_api")
    edge = os.path.join(os.environ.get("ProgramFiles(x86)", ""), "Microsoft", "Edge", "Application", "msedge.exe")
    if not os.path.isfile(edge):
        pytest.skip("Microsoft Edge is unavailable")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    env = dict(os.environ, SQLITE_PATH=str(tmp_path / "operator.db"),
               OPERATOR_PASSWORD="isolated-test-password", SESSION_SECRET="s" * 40)
    for key in ("VERCEL", "DATABASE_URL", "DISPATCHER_STORAGE_SECRET", "ENABLE_REAL_CALLS"):
        env.pop(key, None)
    for key in list(env):
        if key.startswith("VOX_") or key in ("GATEWAY_SECRET", "GATEWAY_PUBLIC_URL", "DISPATCHER_EMBEDDED"):
            env.pop(key, None)
    if phone_mode:
        env.update(ENABLE_REAL_CALLS="1", DISPATCHER_EMBEDDED="1")
    server = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app:app", "--host", "127.0.0.1", "--port", str(port)],
        env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    url = f"http://127.0.0.1:{port}"
    try:
        for _ in range(100):
            try:
                urllib.request.urlopen(url + "/healthz", timeout=1).close()
                break
            except OSError:
                if server.poll() is not None:
                    pytest.fail("Test server exited")
                time.sleep(.1)
        else:
            pytest.fail("Test server did not start")
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=edge, headless=True)
            page = browser.new_page()
            page.goto(url)
            page.get_by_role("heading", name="Вход оператора").wait_for()
            assert page.locator("main").is_hidden()
            page.locator("#password").fill("wrong")
            page.get_by_role("button", name="Войти").click()
            page.get_by_text("Неверный пароль").wait_for()
            page.locator("#password").fill("isolated-test-password")
            page.get_by_role("button", name="Войти").click()
            page.locator("main:not([hidden])").wait_for()
            page.locator("#name").fill("Тест")
            page.locator("#phone").fill("+70000000001")
            page.get_by_role("button", name="Добавить").click()
            page.get_by_text("Получатель добавлен.").wait_for()
            assert page.get_by_role("checkbox", name="Звонить: Тест").is_checked()
            if phone_mode:
                assert page.locator("#realtimeOption").is_hidden()
                assert page.locator("#phoneMode").is_checked()
                page.locator("#message").fill("Проверка")
                confirmations = []

                def intercept_action(route):
                    body = route.request.post_data_json
                    if body.get("op") == "phone_confirm":
                        confirmations.append(body)
                        route.fulfill(status=400, json={"detail": "Simulated provider"})
                    else:
                        route.continue_()

                page.route("**/api/v1/action", intercept_action)
                page.on("dialog", lambda dialog: dialog.accept())
                page.get_by_role("button", name="Обзвонить отмеченных").click()
                page.get_by_text("Simulated provider").wait_for()
                assert len(confirmations) == 1
            page.get_by_role("button", name="Выйти").click()
            page.get_by_role("heading", name="Вход оператора").wait_for()
            assert page.locator("main").is_hidden()
            browser.close()
    finally:
        server.terminate()
        server.wait(timeout=10)
