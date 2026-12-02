# Prompta | Plataforma de diários oficiais

**Para entrar como root e cadastrar a equipe, consulte [Como entrar no Prompta como root](automation_server/dev/acesso-root.md).**

Para instalar o painel e operar os boletins, consulte o [guia de operação](docs/new-product/operacao.md).

<details>
<summary>Referência técnica do Automation Server legado</summary>

<p align="center">
  Plataforma containerizada para agendar, executar, monitorar e distribuir automações de Diários Oficiais brasileiros.
  <br />
  FastAPI, APScheduler, PostgreSQL persistente, Nginx e pipelines Python de scraping, análise textual e envio de e-mail.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white" alt="Python" />
  <img src="https://img.shields.io/badge/FastAPI-0.115.12-009688?logo=fastapi&logoColor=white" alt="FastAPI" />
  <img src="https://img.shields.io/badge/APScheduler-3.10.4-2563EB?logo=python&logoColor=white" alt="APScheduler" />
  <img src="https://img.shields.io/badge/PostgreSQL-14-4169E1?logo=postgresql&logoColor=white" alt="PostgreSQL" />
  <img src="https://img.shields.io/badge/Docker_Compose-2.x-2496ED?logo=docker&logoColor=white" alt="Docker Compose" />
  <img src="https://img.shields.io/badge/Nginx-1.27-009639?logo=nginx&logoColor=white" alt="Nginx" />
  <img src="https://img.shields.io/badge/Playwright-1.54-2EAD33?logo=playwright&logoColor=white" alt="Playwright" />
  <img src="https://img.shields.io/badge/Gemini-API-8E75B2?logo=google&logoColor=white" alt="Gemini API" />
</p>

---

## Índice

- [Sobre o Projeto](#sobre-o-projeto)
- [Arquitetura do Sistema](#arquitetura-do-sistema)
- [Stack Tecnológica](#stack-tecnológica)
- [Estrutura do Projeto](#estrutura-do-projeto)
- [Workflow Crítico](#workflow-crítico)
- [Pré-requisitos](#pré-requisitos)
- [Instalação e Execução](#instalação-e-execução)
- [Variáveis de Ambiente](#variáveis-de-ambiente)
- [Referência de Endpoints](#referência-de-endpoints)
- [Acesso aos Serviços](#acesso-aos-serviços)
- [Comandos Úteis](#comandos-úteis)
- [Modelo de Dados](#modelo-de-dados)
- [Persistência e Segurança Operacional](#persistência-e-segurança-operacional)
- [Desenvolvimento Local e Qualidade](#desenvolvimento-local-e-qualidade)
- [Licença](#licença)

---

## Sobre o Projeto

### Problema

Acompanhamento de Diários Oficiais exige uma operação recorrente: acessar fontes diferentes, baixar publicações, extrair texto, filtrar assuntos relevantes, gerar sínteses e enviar boletins para listas específicas. Quando esse processo depende de execução manual, ele perde rastreabilidade, falha em horários críticos e dificulta a manutenção de destinatários e parâmetros por automação.

### Solução

O **FSB Automation Server** centraliza essa operação em uma plataforma web com execução programada e persistência transacional:

- **Dashboard operacional** para acompanhar status, histórico, logs e próximos horários.
- **Scheduler dedicado** em container próprio, separado do processo web, para reduzir acoplamento e facilitar observabilidade.
- **PostgreSQL persistente** para preservar agendamentos, destinatários e histórico mesmo após recriação de containers.
- **Execução isolada por subprocesso** para cada automação, evitando que um script bloqueie a aplicação web.
- **Cadastro de destinatários por job**, injetado nos scripts via `AUTOMATION_RECIPIENTS_1` e `AUTOMATION_RECIPIENTS_2`.
- **Pipelines de coleta e análise** com Playwright, Requests, PyMuPDF, pdfplumber, NLP e Gemini API.
- **Logs físicos por execução**, associados ao registro no banco para auditoria e troubleshooting.

---

## Arquitetura do Sistema

```text
┌──────────────────────────────────────────────────────────────────────────────┐
│                              Host Docker                                     │
│                                                                              │
│  Browser                                                                     │
│    │                                                                         │
│    │ HTTP :8084                                                              │
│    ▼                                                                         │
│  ┌──────────────────────┐        proxy_pass         ┌──────────────────────┐ │
│  │ frontend             │ ────────────────────────▶ │ dashboard            │ │
│  │ Nginx reverse proxy  │                           │ FastAPI + Jinja2     │ │
│  │ Porta 8084 -> 80     │                           │ Porta 8010           │ │
│  └──────────────────────┘                           └──────────┬───────────┘ │
│                                                                  │             │
│                                                                  │ psycopg     │
│                                                                  ▼             │
│  ┌──────────────────────┐       psycopg              ┌──────────────────────┐ │
│  │ scheduler            │ ─────────────────────────▶ │ postgres             │ │
│  │ APScheduler service  │                            │ PostgreSQL 14        │ │
│  │ 36 cron slots        │ ◀───────────────────────── │ volume persistente   │ │
│  └──────────┬───────────┘      scheduler_jobs        └──────────────────────┘ │
│             │                                                                │
│             │ subprocess                                                     │
│             ▼                                                                │
│  ┌────────────────────────────────────────────────────────────────────────┐  │
│  │ automations/                                                           │  │
│  │ diario_uniao | dou_seta | governo_sp | governo_rj | prefeitura | ...   │  │
│  └──────────┬──────────────────────────┬───────────────────────┬─────────┘  │
│             │                          │                       │            │
│             ▼                          ▼                       ▼            │
│       Portais públicos             Gemini API              Gmail SMTP        │
│       InLabs / governos            sumarização             envio TLS         │
└──────────────────────────────────────────────────────────────────────────────┘
```

### Comunicação entre Serviços

| De | Para | Protocolo | Descrição |
|---|---|---|---|
| `Browser` | `frontend` | HTTP | Acesso principal ao painel em `localhost:8084`. |
| `frontend` | `dashboard` | HTTP interno | Nginx encaminha todas as rotas para FastAPI. |
| `dashboard` | `postgres` | TCP / `psycopg` | CRUD de agendamentos, destinatários e histórico. |
| `scheduler` | `postgres` | TCP / `psycopg` | Lê preferências de agendamento e registra execuções. |
| `scheduler` | `automation scripts` | `subprocess` | Dispara scripts Python conforme cron e timezone. |
| `automation scripts` | Fontes externas | HTTPS | Baixa publicações em portais oficiais e APIs públicas. |
| `automation scripts` | Gemini API | HTTPS | Gera análise e resumo textual das publicações. |
| `automation scripts` | Gmail SMTP | SMTP TLS `587` | Envia boletins para listas parametrizadas. |

### Evolução Arquitetural

O projeto começou como uma coleção de scripts de automação. A arquitetura atual consolida esses scripts em um servidor operacional:

1. **Scripts isolados**: cada Diário Oficial mantém sua lógica em `automation_server/automations`.
2. **Dashboard FastAPI**: adiciona interface de operação, execução manual, histórico e cadastro de destinatários.
3. **Banco central**: move parâmetros críticos para PostgreSQL, evitando configuração espalhada em código.
4. **Scheduler dedicado**: separa agendamento do processo web para tornar o disparo previsível e auditável.
5. **Runtime containerizado**: padroniza execução via Docker Compose com volume persistente para dados operacionais.

---

## Stack Tecnológica

### Backend e Orquestração

| Tecnologia | Versão | Papel |
|---|---:|---|
| Python | `3.13` no container | Runtime principal da aplicação e das automações. |
| FastAPI | `0.115.12` | Dashboard, rotas HTTP e endpoints JSON. |
| Uvicorn | `0.34.0` | Servidor ASGI do dashboard. |
| Jinja2 | `3.1.5` | Templates HTML da interface operacional. |
| APScheduler | `3.10.4` | Agendamento com cron, timezone e controle de misfire. |
| psycopg | `3.2.9` | Driver PostgreSQL usado pelo core da aplicação. |

### Dados, NLP e IA

| Tecnologia | Versão | Papel |
|---|---:|---|
| PostgreSQL | `14-alpine` | Persistência de schedules, runs e destinatários. |
| Pandas | `2.2.3` | Tratamento tabular nos scripts de automação. |
| SpaCy | `3.8.7` | Processamento de linguagem natural em português. |
| NLTK | `3.9.1` | Tokenização e recursos auxiliares de NLP. |
| Google Generative AI | `0.8.5` | Integração com Gemini para sumarização textual. |
| Google GenAI | `1.30.0` | Cliente moderno da API Gemini em automações específicas. |

### Coleta e Extração

| Tecnologia | Versão | Papel |
|---|---:|---|
| Playwright | `1.54.0` | Navegação headless e scraping de portais. |
| Requests | `2.32.3` | Chamadas HTTP síncronas. |
| httpx | `0.28.1` | Cliente HTTP alternativo. |
| BeautifulSoup4 | `4.13.4` | Parsing HTML. |
| PyMuPDF | `1.26.4` | Extração de texto de PDF. |
| pdfplumber | `0.11.7` | Extração estruturada de PDF. |

### Infraestrutura

| Tecnologia | Versão | Papel |
|---|---:|---|
| Docker Compose | `2.x` | Orquestração local dos serviços. |
| Nginx | `1.27-alpine` | Reverse proxy e entrada web. |
| Docker Volume | `deployment_postgres_data` | Persistência física do PostgreSQL. |

---

## Estrutura do Projeto

```bash
FSB-Server-automacao/
├── README.md                                  # Documentação principal
├── automation_server/
│   ├── app.py                                 # FastAPI: UI, endpoints e startup
│   ├── requirements.txt                       # Dependências Python do runtime Docker
│   ├── pyproject.toml                         # Metadados do pacote
│   ├── core/
│   │   ├── db.py                              # Schema SQL e operações PostgreSQL
│   │   ├── jobs.py                            # Registro das automações disponíveis
│   │   ├── runner.py                          # Execução dos scripts como subprocessos
│   │   ├── scheduler.py                       # Sincronização e disparo APScheduler
│   │   ├── scheduler_service.py               # Processo dedicado do container scheduler
│   │   ├── schedule_utils.py                  # Normalização de horários e crons
│   │   ├── settings.py                        # Configuração por env vars
│   │   └── default_recipients.py              # Seed inicial de destinatários
│   ├── automations/
│   │   ├── diario_uniao/                      # Governo Federal
│   │   ├── dou_seta/                          # DOU SETA
│   │   ├── governo_sp/                        # Diário Oficial SP
│   │   ├── governo_rj/                        # Diário Oficial RJ
│   │   ├── prefeitura/                        # Prefeitura SP
│   │   └── saquarema/                         # Prefeitura Saquarema
│   ├── templates/                             # Páginas Jinja2 do dashboard
│   ├── static/                                # CSS e assets estáticos
│   ├── deployment/
│   │   ├── docker-compose.yml                 # postgres, dashboard, scheduler e frontend
│   │   ├── services/dashboard/Dockerfile      # Imagem Python com browsers/NLP
│   │   ├── services/frontend/Dockerfile       # Imagem Nginx
│   │   └── nginx/frontend.conf                # Reverse proxy para dashboard
│   ├── logs/dashboard/                        # Logs físicos das execuções
│   ├── scripts/                               # Setup, seed e utilitários
│   └── tests/                                 # Testes do projeto
└── start.sh
```

---

## Workflow Crítico

```text
Operador
  │
  │ configura horários e destinatários
  ▼
Dashboard FastAPI
  │
  │ grava scheduler_jobs / recipients
  ▼
PostgreSQL
  ▲
  │ lê agendamentos habilitados
  │
Scheduler Service
  │
  │ cron + timezone America/Sao_Paulo
  ▼
Runner
  │
  │ cria execution_run = running
  │ injeta AUTOMATION_RECIPIENTS_1 / AUTOMATION_RECIPIENTS_2
  │ executa subprocesso Python
  ▼
Automation Script
  │
  ├── coleta publicação
  ├── extrai texto/PDF
  ├── aplica filtros e regras editoriais
  ├── chama Gemini API
  ├── monta boletim
  └── envia e-mail via Gmail SMTP
  │
  ▼
Runner
  │
  │ atualiza execution_run com status, duração, exit_code e log_file
  ▼
Dashboard
```

### Regras Operacionais

| Etapa | Comportamento |
|---|---|
| Timezone | Os crons são calculados em `America/Sao_Paulo`. |
| Circuit breaker diário | Se já existe execução `success` para o job no dia, slots seguintes são ignorados. |
| Slots múltiplos | Cada job pode ter vários horários no mesmo dia para fallback operacional. |
| Execução manual | Rotas `/runs/execute` e `/runs/execute_test` disparam jobs sob demanda. |
| Auditoria | Cada execução gera registro em `execution_runs` e arquivo em `logs/dashboard`. |
| Destinatários | Scripts recebem listas vindas do banco por variáveis de ambiente. |

---

## Pré-requisitos

| Dependência | Versão mínima | Observação |
|---|---:|---|
| Docker Engine | `24+` | Necessário para containers. |
| Docker Compose | `2.x` | Usado via `docker compose`. |
| Git | qualquer versão recente | Clone e versionamento. |
| Python local | `3.11+` | Opcional, apenas para execução sem Docker ou comandos locais. |

Para operação padrão, use Docker Compose. O container `dashboard` já instala Playwright Chromium, modelos NLP e dependências Python.

---

## Instalação e Execução

1. Clone o repositório:

```bash
git clone https://github.com/fsbholding/automacao-prompta.git
cd automacao-prompta/automation_server
```

2. Crie o arquivo de ambiente:

```bash
cp .env.example .env
```

3. Preencha credenciais reais em `automation_server/.env`.

4. Suba os serviços:

```bash
docker compose -f deployment/docker-compose.yml up -d --build
```

5. Verifique a saúde dos containers:

```bash
docker compose -f deployment/docker-compose.yml ps
```

### Serviços Criados

| Serviço | Container | Porta | Função |
|---|---|---:|---|
| Frontend | `deployment-frontend-1` | `8084` | Entrada web via Nginx. |
| Dashboard | `deployment-dashboard-1` | `8010` | FastAPI, templates, endpoints e CRUD operacional. |
| Scheduler | `deployment-scheduler-1` | interna | Processo dedicado do APScheduler. |
| PostgreSQL | `deployment-postgres-1` | `5432` | Banco principal com volume persistente. |

---

## Variáveis de Ambiente

### Servidor

| Variável | Descrição | Exemplo |
|---|---|---|
| `AUTOMATION_SERVER_HOST` | Host usado pelo Uvicorn em execução local. | `127.0.0.1` |
| `AUTOMATION_SERVER_PORT` | Porta do dashboard FastAPI. | `8010` |
| `FRONTEND_PORT` | Porta pública do Nginx. | `8084` |
| `AUTOMATION_UI_TIMEZONE` | Timezone de exibição e cálculo operacional. | `America/Sao_Paulo` |
| `ENABLE_EMBEDDED_SCHEDULER` | Liga scheduler dentro do dashboard. No Docker fica desligado. | `false` |

### Banco

| Variável | Descrição | Exemplo |
|---|---|---|
| `DB_USER` | Usuário PostgreSQL. | `app` |
| `DB_PASS` | Senha PostgreSQL. | `secret` |
| `DB_NAME` | Nome do banco. | `automationdb` |
| `DB_PORT` | Porta exposta do Postgres no host. | `5432` |
| `DATABASE_URL` | DSN usado pela aplicação. No Docker aponta para o service name `postgres`. | `postgresql://app:secret@postgres:5432/automationdb` |

### Integrações Externas

| Variável | Descrição | Exemplo |
|---|---|---|
| `GEMINI_API_KEY` | Chave da API Gemini. | `AIza...` |
| `GMAIL_USER` | Conta remetente. | `automacao@empresa.com` |
| `GMAIL_APP_PASSWORD` | App password do Gmail. | `xxxx xxxx xxxx xxxx` |
| `INLABS_USER` | Usuário InLabs para DOU. | `usuario@dominio.com` |
| `INLABS_PASSWORD` | Senha InLabs. | `senha` |

---

## Referência de Endpoints

### Interface e Operação

| Método | Rota | Descrição |
|---|---|---|
| `GET` | `/` | Visão geral dos jobs, últimos runs e próximos agendamentos. |
| `GET` | `/schedules` | Tela de agendamentos. |
| `POST` | `/schedules/sync` | Recalcula e sincroniza os jobs no banco. |
| `POST` | `/schedules/toggle` | Ativa ou desativa agendamento de um job. |
| `POST` | `/schedules/update` | Atualiza modo, dia e slots de horário. |
| `GET` | `/runs` | Lista histórico de execuções. |
| `GET` | `/runs/{run_id}` | Mostra detalhe e log de uma execução. |
| `POST` | `/runs/execute` | Executa job manualmente. |
| `POST` | `/runs/execute_test` | Executa em modo teste com destinatário controlado. |
| `POST` | `/runs/delete` | Remove um run do histórico. |
| `POST` | `/runs/clear` | Limpa histórico de execuções. |
| `GET` | `/recipients` | Lista e filtra destinatários. |
| `POST` | `/recipients/add` | Adiciona destinatário. |
| `POST` | `/recipients/edit` | Edita destinatário. |
| `POST` | `/recipients/delete` | Remove destinatário. |

### API JSON

| Método | Rota | Descrição |
|---|---|---|
| `GET` | `/api/runs/{run_id}` | Status, metadados e log textual de uma execução. |
| `GET` | `/api/recipients/{job_id}` | Destinatários cadastrados para um job. |
| `GET` | `/health` | Health check do dashboard. |

---

## Acesso aos Serviços

| Serviço | URL | Notas |
|---|---|---|
| Painel principal | `http://localhost:8084` | Entrada recomendada para operação. |
| Dashboard direto | `http://localhost:8010` | Útil para debug sem Nginx. |
| Swagger FastAPI | `http://localhost:8010/docs` | Documentação automática dos endpoints. |
| PostgreSQL | `localhost:5432` | Credenciais definidas no `.env`. |

---

## Comandos Úteis

Execute os comandos abaixo a partir de `automation_server/`.

```bash
# Subir stack completa
docker compose -f deployment/docker-compose.yml up -d --build

# Ver containers
docker compose -f deployment/docker-compose.yml ps

# Logs do dashboard
docker compose -f deployment/docker-compose.yml logs -f dashboard

# Logs do scheduler dedicado
docker compose -f deployment/docker-compose.yml logs -f scheduler

# Acessar PostgreSQL
docker compose -f deployment/docker-compose.yml exec postgres \
  psql -U app -d automationdb

# Parar containers sem apagar dados
docker compose -f deployment/docker-compose.yml down

# Recriar containers preservando volume
docker compose -f deployment/docker-compose.yml up -d --build --force-recreate
```

### Makefile

```bash
make up          # docker compose -f deployment/docker-compose.yml up -d
make down        # docker compose -f deployment/docker-compose.yml down
make migrate     # executa db.init_db()
make seed-dev    # seed de desenvolvimento
make test        # pytest tests -v
make dashboard   # uvicorn local com reload
```

---

## Modelo de Dados

O schema é criado e evoluído por `automation_server/core/db.py` via `CREATE TABLE IF NOT EXISTS` e `ALTER TABLE ADD COLUMN IF NOT EXISTS`.

```text
┌──────────────────────────────┐
│ scheduler_jobs               │
├──────────────────────────────┤
│ job_id PK                    │
│ cron_expression              │
│ workflow_file                │
│ next_run_at                  │
│ is_enabled                   │
│ fallback_crons               │
│ schedule_details             │
│ schedule_override_cron       │
│ schedule_mode                │
│ schedule_time_slots          │
│ schedule_weekday             │
│ retry_enabled                │
│ retry_attempts               │
│ retry_interval_minutes       │
└───────────────┬──────────────┘
                │ 1:N
                ▼
┌──────────────────────────────┐
│ execution_runs               │
├──────────────────────────────┤
│ id PK                        │
│ job_id                       │
│ trigger_type                 │
│ status                       │
│ started_at                   │
│ ended_at                     │
│ duration_seconds             │
│ exit_code                    │
│ email_status                 │
│ log_file                     │
│ summary                      │
└──────────────────────────────┘

┌──────────────────────────────┐
│ recipients                   │
├──────────────────────────────┤
│ id PK                        │
│ job_id                       │
│ name                         │
│ email                        │
│ area                         │
│ list_number                  │
│ created_at                   │
└──────────────────────────────┘
```

### Tabelas Principais

| Tabela | Papel |
|---|---|
| `scheduler_jobs` | Parametrização dos jobs, horários, status ativo/inativo e próximo disparo. |
| `execution_runs` | Histórico de execuções manuais, testes e agendadas. |
| `recipients` | Cadastro de destinatários por automação e lista. |

---

## Persistência e Segurança Operacional

O PostgreSQL usa volume nomeado:

```yaml
volumes:
  postgres_data:
    name: deployment_postgres_data
```

Esse volume preserva:

- horários configurados em `scheduler_jobs`;
- usuários e destinatários em `recipients`;
- histórico operacional em `execution_runs`;
- metadados do próprio PostgreSQL.

Comandos seguros:

```bash
docker compose -f deployment/docker-compose.yml down
docker compose -f deployment/docker-compose.yml up -d --build
```

Comando destrutivo para os dados:

```bash
docker compose -f deployment/docker-compose.yml down -v
```

Não use `down -v` em produção ou em ambientes onde os horários e cadastros precisam ser preservados.

---

## Desenvolvimento Local e Qualidade

### Execução local sem Docker

```bash
cd automation_server
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
uvicorn src.dashboard.main:app --host 127.0.0.1 --port 8010 --reload
```

Para que a aplicação local acesse o banco do Docker, use em `.env`:

```env
DATABASE_URL=postgresql://app:secret@localhost:5432/automationdb
```

### Verificações

```bash
python -m compileall app.py core
pytest tests -v
```

### Observabilidade em desenvolvimento

```bash
docker compose -f deployment/docker-compose.yml logs -f scheduler
docker compose -f deployment/docker-compose.yml logs -f dashboard
Get-ChildItem logs/dashboard | Sort-Object LastWriteTime -Descending
```

---

</details>

## Licença

Uso interno e proprietário da FSB. Redistribuição, publicação externa ou uso fora do contexto autorizado dependem de aprovação formal da organização.
