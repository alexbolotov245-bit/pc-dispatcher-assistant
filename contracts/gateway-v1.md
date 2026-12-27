# Шлюз v1

Канонический OpenAPI — `gateway-v1.json`. VoxEngine вызывает `POST /api/v1/bootstrap` и `POST /api/v1/events` по публичному HTTPS. Оба запроса содержат `X-Event-Time` (Unix секунды) и `X-Event-Signature` (hex HMAC-SHA256 от UTF-8 `timestamp + "." + raw_body`). `GATEWAY_SECRET` содержит не менее 32 символов; окно подписи 300 секунд.

Bootstrap: `{ "correlation_id": "uuid" }`. Ответ содержит сохранённые на момент запуска `message`, `phrase`, `name`, `phone`. Оркестратор отдаёт данные только для активного вызова.

Event: `{ "event_id": "uuid", "correlation_id": "uuid", "type": "connected|assistant|worker|ended", "text": "...", "reason": "..." }`. `text` обязателен для реплик. Оркестратор сохраняет буквальный текст и проверяет дубликат `event_id`. Повтор идентичного события возвращает `accepted=false`, конфликт — 409. Событие `ended` переводит очередь к следующему работнику; факт соединения не считается подтверждением.

Это подпись сценария VoxEngine с секретом Voximplant Secrets, а не подпись нативного callback Management API. Шлюз проверяет подпись и передаёт событие во внутренний API оркестратора. Аудио через HTTP-шлюз не передаётся и не записывается.

