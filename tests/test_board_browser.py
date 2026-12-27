"""Isolated browser regression for retrying a subset. No real calls or microphone."""
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
import uuid

import pytest


def test_retry_preserves_other_workers(tmp_path):
    playwright = pytest.importorskip("playwright.sync_api")
    edge = os.path.join(os.environ.get("ProgramFiles(x86)", ""), "Microsoft", "Edge", "Application", "msedge.exe")
    if not os.path.isfile(edge):
        pytest.skip("Microsoft Edge is unavailable")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    env = dict(os.environ, SQLITE_PATH=str(tmp_path / "test.db"))
    for key in ("VERCEL", "DATABASE_URL", "SPEECH_URL", "OPERATOR_PASSWORD", "SESSION_SECRET"):
        env.pop(key, None)
    server_log = (tmp_path / "server.log").open("w", encoding="utf-8")
    server = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app:app", "--host", "127.0.0.1", "--port", str(port)],
        env=env, stdin=subprocess.DEVNULL, stdout=server_log, stderr=subprocess.STDOUT,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )

    def action(body, key=None):
        headers = {"Content-Type": "application/json"}
        if key:
            headers["Idempotency-Key"] = key
        req = urllib.request.Request(url + "/api/v1/action", json.dumps(body).encode(), headers)
        with urllib.request.urlopen(req, timeout=5) as response:
            return json.load(response)

    try:
        for _ in range(100):
            if server.poll() is not None:
                pytest.fail("Test server exited: " + (tmp_path / "server.log").read_text(encoding="utf-8"))
            try:
                urllib.request.urlopen(url + "/healthz", timeout=1).close()
                break
            except OSError:
                time.sleep(.1)
        else:
            pytest.fail("Test server did not start")
        action({"op": "add", "name": "Соколов", "phone": "+70000000001"})
        state = action({"op": "add", "name": "Орлов", "phone": "+70000000002"})
        ids = [w["id"] for w in state["workers"]]
        state = action({"op": "voice_start", "ids": ids, "message": "Инструктаж"}, str(uuid.uuid4()))
        cid = state["campaigns"][0]["id"]
        action({"op": "voice_event", "id": cid, "worker_id": ids[0], "message": "Соколов. Да, я буду."})
        action({"op": "voice_event", "id": cid, "worker_id": ids[1], "message": "Нет"})
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=edge, headless=True)
            page = browser.new_page()
            page.add_init_script("if (window.speechSynthesis) speechSynthesis.speak = u => { if(u.text.includes('Сообщаю')) setTimeout(() => u.onend?.(), 0); };")
            page.goto(url)
            page.locator("main:not([inert])").wait_for()
            page.get_by_role("checkbox", name="Звонить: Орлов").uncheck()
            page.get_by_role("button", name="Повторить выбранным").click()
            page.get_by_text("Соколов · Ожидание результата").wait_for()
            page.get_by_text("Орлов · Отрицательный ответ").wait_for()
            page.locator(".boardRow").filter(has_text="Орлов").locator(".quote").get_by_text("Нет", exact=True).wait_for()
            page.get_by_role("button", name="Закончить текущий обзвон, создать новый").click()
            page.locator(".sessionCard").first.wait_for()
            page.locator(".sessionCard summary").first.click()
            page.locator(".sessionCard").first.get_by_text("Сообщение: Инструктаж").first.wait_for()
            page.locator("#message").fill("Новый инструктаж")
            page.get_by_role("button", name="Обзвонить отмеченных").click()
            page.get_by_role("button", name="Отменить вызов").click()
            page.get_by_text("Вызов отменён пользователем", exact=True).first.wait_for()
            page.get_by_role("button", name="Продолжить дозвон").click()
            page.locator("#transcript").get_by_text("Ранее мы вам звонили", exact=False).wait_for()
            page.locator("#reply").fill("Нет")
            page.get_by_role("button", name="Отправить ответ").click()
            page.locator("#voiceControls").wait_for(state="hidden")
            assert page.get_by_role("button", name="Продолжить дозвон").is_enabled()
            page.get_by_role("checkbox", name="Звонить: Орлов").check()
            page.get_by_role("button", name="Обзвонить отмеченных").click()
            page.locator("#cancelCall").wait_for()
            page.locator("#cancelCall").click()
            playwright.expect(page.locator("#stage")).to_contain_text("Орлов")
            page.locator("#cancelCall").click()
            page.locator("#voiceControls").wait_for(state="hidden")
            page.locator("#missedReport").wait_for()
            page.get_by_role("button", name="Обзвонить отмеченных").click()
            page.locator("#stop").click()
            page.get_by_role("button", name="Продолжить дозвон").click()
            playwright.expect(page.locator("#stage")).to_contain_text("Орлов")
            page.locator("#cancelCall").click()
            page.locator("#voiceControls").wait_for(state="hidden")
            browser.close()
    finally:
        server.terminate()
        server.wait(timeout=10)
        server_log.close()
