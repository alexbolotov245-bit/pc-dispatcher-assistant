FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir "fastapi>=0.115,<1" "uvicorn>=0.30,<1"
COPY services/__init__.py services/dialogue.py services/dialogue_api.py services/tracing.py ./services/
CMD ["uvicorn","services.dialogue_api:app","--host","0.0.0.0","--port","8001"]
