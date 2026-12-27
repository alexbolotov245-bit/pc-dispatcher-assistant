FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir "fastapi>=0.115,<1" "uvicorn>=0.30,<1"
COPY app.py ./
COPY services/__init__.py services/commands.py services/orchestration_client.py services/tracing.py services/voice_lab.py ./services/
COPY public/ ./public/
CMD ["uvicorn","app:app","--host","0.0.0.0","--port","8000"]
