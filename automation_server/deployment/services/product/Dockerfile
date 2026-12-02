FROM python:3.12-slim@sha256:229a2c5bfa27522db7815ea81f9bed70af17ccb9de9fc7ad142b1877b5830d36 AS runtime
WORKDIR /app
COPY automation_server/src/prompta/requirements.lock requirements.lock
RUN --mount=type=cache,target=/root/.cache/pip pip install -r requirements.lock && pip check && python -c "from langchain.agents import create_agent; from langchain_google_genai import ChatGoogleGenerativeAI; from langgraph.checkpoint.postgres import PostgresSaver"
RUN useradd -m -u 10001 product
FROM runtime AS browser-runtime
USER root
ENV PRODUCT_CHROMIUM=/usr/bin/chromium
RUN apt-get update && apt-get install -y --no-install-recommends chromium && rm -rf /var/lib/apt/lists/*
FROM runtime AS application
COPY automation_server/src/prompta /app/src/prompta
COPY automation_server/core/jobs.py automation_server/core/workflow_parser.py automation_server/core/schedule_utils.py /app/core/
COPY automation_server/automations/diario_uniao/regras_diario_uniao.csv /app/automations/diario_uniao/regras_diario_uniao.csv
COPY automation_server/automations/dou_seta/regras_douseta.csv /app/automations/dou_seta/regras_douseta.csv
COPY automation_server/automations/governo_rj/regras_govrj.csv /app/automations/governo_rj/regras_govrj.csv
COPY automation_server/automations/governo_sp/regras_govsp.csv /app/automations/governo_sp/regras_govsp.csv
COPY automation_server/automations/prefeitura/regras_prefeitura.csv /app/automations/prefeitura/regras_prefeitura.csv
COPY automation_server/automations/prefeitura_teste/regras_prefeitura_teste.csv /app/automations/prefeitura_teste/regras_prefeitura_teste.csv
COPY automation_server/automations/saquarema/regras_saquarema.csv /app/automations/saquarema/regras_saquarema.csv
COPY automation_server/automations/ssp_sp/regras_ssp.csv /app/automations/ssp_sp/regras_ssp.csv
COPY automation_server/automations/ssp_sp/parser_doe.py /app/automations/ssp_sp/
COPY automation_server/automations/governo_rj/parser_atos.py /app/automations/governo_rj/
COPY automation_server/automations/saquarema/parser_atos.py /app/automations/saquarema/
COPY .github/workflows /app/.github/workflows
ENV PYTHONPATH=/app:/app/src PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER product
FROM browser-runtime AS browser
COPY --from=application /app /app
ENV PYTHONPATH=/app:/app/src PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER product
FROM application AS product

