FROM python:3.13-slim-bookworm
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py .
COPY core ./core
COPY src ./src
COPY static ./static
COPY templates ./templates
COPY config ./config
COPY automations ./automations
RUN pip install --no-cache-dir itsdangerous==2.2.0
COPY automations/ssp_sp/local/.base/ /app/
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 ENABLE_EMBEDDED_SCHEDULER=false
CMD ["uvicorn", "automations.ssp_sp.local.app:app", "--host", "0.0.0.0", "--port", "8010"]
