# Паспорта сервисов

## Orchestrator 1.0.0

Статус tested для локальной симуляции. Владелец списка, сессий и результатов. Контракт `contracts/orchestrator-v1.json`, операции state и action. Доступ по серверному токену, команды с Idempotency-Key. Повтор возвращает текущее состояние, конфликт даёт 409. Сборка `docker/orchestrator.Dockerfile`. Worker использует ту же сборку с командой `python -m services.worker`. Переменные ORCHESTRATOR_TOKEN, DIALOGUE_URL, SQLITE_PATH либо DATABASE_URL. Health и readiness доступны на порту 8000. Тесты `tests/test_service_boundaries.py`.

## Web 1.0.0

Статус tested для локальной симуляции. Владелец пользовательского интерфейса и проверки входа. Передаёт команды оркестратору по HTTP, не хранит его БД. Сборка `docker/web.Dockerfile`. Настройка ORCHESTRATOR_URL, ORCHESTRATOR_TOKEN, OPERATOR_PASSWORD, SESSION_SECRET. Контракт `contracts/api-v1.json`. Health и readiness на порту 8000.

## Dialogue 1.0.0

Статус tested для локальной симуляции. Stateless, владелец правил классификации и уточнений. Контракт `contracts/dialogue-v1.json`. Сборка `docker/dialogue.Dockerfile`, порт 8001. Запускается независимо, данные кампаний не хранит.

## Gateway inbox 1.0.0

Владелец входящего журнала шлюза. Контракт contracts/gateway-v1.md. Запуск uvicorn services.gateway_events:app --port 8002 с отдельной БД и GATEWAY_SECRET. Проверяет HMAC, время и повтор ID. Статус прототип. Не принимает нативные Voximplant callbacks.

## Speech и telephony

services/local_speech.py содержит адаптеры Vosk и Piper. Нужны локальные модели и проверка лицензий. Vosk принимает PCM16 с согласованной частотой. Piper выдаёт PCM с частотой модели. Преобразование в телефонный кодек остаётся задачей media gateway. services/voximplant.py содержит защищённый вызов Management API. Для вызова нужны ENABLE_REAL_CALLS=1, VOX_API_KEY, VOX_ACCOUNT_ID, VOX_RULE_ID и reviewed=True. Рабочий сценарий VoxEngine и подключение к UI отсутствуют. Статус прототип, интеграция с провайдером не проверена.

## Дополнение: телефонная цепочка

Разделы выше о прототипе устарели для текущего кода. `telephony_campaign.py` владеет очередью и результатами у оркестратора. `worker.py` выполняет последовательные запросы Voximplant. `gateway_events.py` работает как отдельный stateless сервис, проверяет подпись и передаёт события владельцу данных. `voximplant/dispatcher.js` обслуживает аудиодиалог на стороне Voximplant; OpenAI Realtime обеспечивает STT, диалог и Cedar TTS. OpenAPI шлюза находится в `contracts/gateway-v1.json`, описание подписи — в `contracts/gateway-v1.md`. Health/readiness: `/healthz`, `/readyz`; отдельный запуск через Compose `gateway`, `orchestrator`, `worker`. Код проверен автоматическими тестами, платный провайдер — нет.

