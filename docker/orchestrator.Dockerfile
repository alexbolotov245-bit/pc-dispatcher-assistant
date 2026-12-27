FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY services/__init__.py services/commands.py services/campaign.py services/telephony_campaign.py services/voximplant.py services/gateway_events.py services/dialogue_client.py services/store.py services/orchestrator_api.py services/worker.py services/tracing.py ./services/
CMD ["uvicorn","services.orchestrator_api:app","--host","0.0.0.0","--port","8000"]
