---
name: solid-clean-modular-monolith-v3
description: >
  Enterprise modular monolithic architecture v3. Fixed stack: PostgreSQL (data), Redis (cache), 
  RabbitMQ (Celery broker), Neo4j (graphs). Observability via custom Python dashboard 
  (no Prometheus). Internal JWT + Google OAuth2 native auth. Modular structure in src/ with 
  mandatory Docker, seeds, physical logs, and professional documentation.
---

# SOLID Clean Modular Architecture v3.0

> **Fixed Technology Stack:**
> - **Relational Data:** PostgreSQL (mandatory)
> - **Cache:** Redis (mandatory)  
> - **Message Broker:** RabbitMQ (Celery - mandatory)
> - **Graphs:** Neo4j (when necessary)
> - **Observability:** Custom Python dashboard (FastAPI/Streamlit)
> - **Auth:** Internal JWT + Google OAuth2

---

## 1. Mandatory Root Folder Structure
```text
project-root/
├── config/                    # Centralized YAML
│   ├── settings.yaml
│   ├── settings.dev.yaml
│   ├── settings.prod.yaml
│   └── services/
│       ├── api.yaml
│       ├── worker.yaml
│       └── dashboard.yaml      # Dashboard config for observability
├── deployment/                # Mandatory Docker
│   ├── docker-compose.yml
│   ├── docker-compose.dev.yml
│   ├── docker-compose.prod.yml
│   ├── nginx/
│   └── services/
│       ├── api/Dockerfile
│       ├── worker/Dockerfile
│       ├── dashboard/Dockerfile   # Observability Python dashboard
│       └── [service]/Dockerfile
├── docs/
│   ├── architecture.md
│   ├── api-reference.md
│   ├── service-catalog.md
│   ├── modules/
│   │   ├── api.md
│   │   ├── dashboard.md           # Internal dashboard documentation
│   │   └── [service].md
│   └── adr/
├── logs/                        # Structured physical logs
│   ├── api/
│   ├── worker/
│   ├── dashboard/                 # Dashboard's own logs
│   └── [service]/
├── scripts/
│   ├── setup.sh
│   ├── migrate.sh
│   ├── seed/
│   │   ├── base_seed.py
│   │   ├── dev_seed.py
│   │   ├── test_seed.py
│   │   └── service_seeds/
│   └── seed_runner.py
├── src/                         # Modular service container
│   ├── api/                     # Main API (FastAPI)
│   ├── worker/                  # Celery + RabbitMQ
│   ├── dashboard/               # Python observability dashboard
│   ├── agents/                  # AI Agents (optional)
│   ├── mcp/                     # MCP servers (optional)
│   ├── [other_services]/        # WhatsApp, Email, etc.
│   └── shared_libs/
│       ├── domain_types/
│       ├── events/
│       ├── auth/                # JWT + Google OAuth utils
│       └── utils/
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── e2e/
│   └── functional/
├── DEV/                         # Gitignored
├── .env
├── .env.example
├── .gitignore
├── .dockerignore
├── pyproject.toml
├── Makefile
└── README.md
```

---

## 2. Data Stack (Non-Negotiable)

### 2.1 PostgreSQL (Relational - Mandatory)

**Rule:** Every project uses PostgreSQL. SQLite is strictly forbidden.

```yaml
# deployment/docker-compose.yml
services:
  postgres:
    image: postgres:15-alpine
    environment:
      POSTGRES_USER: ${DB_USER:-app}
      POSTGRES_PASSWORD: ${DB_PASS:-secret}
      POSTGRES_DB: ${DB_NAME:-appdb}
      POSTGRES_INITDB_ARGS: "--auth-host=scram-sha-256"
    volumes:
      - postgres_data:/var/lib/postgresql/data
      - ./scripts/init-db:/docker-entrypoint-initdb.d
    ports:
      - "${DB_PORT:-5432}:5432"
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U ${DB_USER:-app}"]
      interval: 10s
      timeout: 5s
      retries: 5
    command: 
      - "postgres"
      - "-c"
      - "max_connections=200"
      - "-c"
      - "shared_buffers=256MB"

  # PgBouncer for connection pooling (production)
  pgbouncer:
    image: pgbouncer/pgbouncer:1.20
    environment:
      DATABASES_HOST: postgres
      DATABASES_PORT: 5432
      DATABASES_DATABASE: ${DB_NAME:-appdb}
      POOL_MODE: transaction
      MAX_CLIENT_CONN: 1000
    depends_on:
      - postgres
    profiles:
      - prod  # Boots only in production
```

### 2.2 Redis (Cache - Mandatory)
**Rule:** Redis is only for caching and sessions, never for Celery broker.

```yaml
  redis:
    image: redis:7-alpine
    command: redis-server --appendonly yes --maxmemory 512mb --maxmemory-policy allkeys-lru
    volumes:
      - redis_data:/data
    ports:
      - "${REDIS_PORT:-6379}:6379"
    healthcheck:
      test: ["CMD", "redis-cli", "ping"]
```

Usage in code:
```python
# Query cache
@cache_redis(ttl=3600)
async def get_user(user_id: str):
    return await repository.find_by_id(user_id)

# Sessions
session_store = RedisSessionStore(redis_client)
```

### 2.3 RabbitMQ (Message Broker - Mandatory for Celery)
**Rule:** Celery ALWAYS uses RabbitMQ as a broker, never Redis. This separates caching and messaging concerns.

```yaml
  rabbitmq:
    image: rabbitmq:3.12-management-alpine
    environment:
      RABBITMQ_DEFAULT_USER: ${RABBIT_USER:-admin}
      RABBITMQ_DEFAULT_PASS: ${RABBIT_PASS:-secret}
      RABBITMQ_DEFAULT_VHOST: /
    volumes:
      - rabbitmq_data:/var/lib/rabbitmq
    ports:
      - "${RABBIT_PORT:-5672}:5672"      # AMQP
      - "${RABBIT_MGMT_PORT:-15672}:15672"  # Management UI
    healthcheck:
      test: rabbitmq-diagnostics -q ping
      interval: 30s
      timeout: 10s
      retries: 5
```

Celery Config:
```python
# src/worker/celery_app.py
from celery import Celery

celery_app = Celery(
    "worker",
    broker="amqp://admin:secret@rabbitmq:5672//",  # RabbitMQ!
    backend="rpc://",  # Result backend (or Redis if preferred, but broker is Rabbit)
    include=["src.worker.tasks"]
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    worker_prefetch_multiplier=1,
    task_acks_late=True,
)
```

### 2.4 Neo4j (Graphs - When Necessary)
**Rule:** Use Neo4j when the domain holds complex relationships (networks, recommendations, knowledge graphs).

```yaml
  neo4j:
    image: neo4j:5.13-community
    environment:
      NEO4J_AUTH: ${NEO4J_USER:-neo4j}/${NEO4J_PASS:-secret}
      NEO4J_PLUGINS: '["apoc", "gds"]'  # APOC and Graph Data Science
    volumes:
      - neo4j_data:/data
      - neo4j_logs:/logs
    ports:
      - "${NEO4J_PORT:-7687}:7687"    # Bolt
      - "${NEO4J_HTTP_PORT:-7474}:7474"  # HTTP
    profiles:
      - graph  # Boots only when necessary
```

Usage:
```python
# src/shared_libs/infrastructure/graph/neo4j_client.py
from neo4j import AsyncGraphDatabase

class Neo4jClient:
    def __init__(self, uri, user, password):
        self.driver = AsyncGraphDatabase.driver(uri, auth=(user, password))
    
    async def find_connections(self, user_id: str, depth: int = 2):
        query = """
        MATCH (u:User {id: $user_id})-[:KNOWS*1..$depth]->(connection)
        RETURN connection
        """
        async with self.driver.session() as session:
            result = await session.run(query, user_id=user_id, depth=depth)
            return [record["connection"] async for record in result]
```

## 3. Authentication (JWT + Google OAuth2)

### 3.1 Auth Architecture
**Rule:** Always implement two flows:
- **Internal Auth:** Email/password + JWT (access + refresh tokens)
- **Google OAuth2:** Login via Google + own JWT

```text
src/shared_libs/auth/
├── __init__.py
├── jwt_handler.py           # JWT generation/validation
├── google_oauth.py          # Google OAuth Client
├── password_service.py      # bcrypt/argon2 hashing
├── dependencies.py          # FastAPI deps (get_current_user)
└── models.py                # UserAuth, TokenPayload
```

### 3.2 JWT Handler (Internal)
```python
# src/shared_libs/auth/jwt_handler.py
from datetime import datetime, timedelta, timezone
from typing import Optional
import jwt
from pydantic import BaseModel

class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"

class JWTHandler:
    def __init__(self, secret: str, algorithm: str = "HS256"):
        self.secret = secret
        self.algorithm = algorithm
        self.access_expire = timedelta(minutes=30)
        self.refresh_expire = timedelta(days=7)
    
    def create_pair(self, subject: str, extra_claims: dict = None) -> TokenPair:
        now = datetime.now(timezone.utc)
        
        access_payload = {
            "sub": subject,
            "iat": now,
            "exp": now + self.access_expire,
            "type": "access",
            **(extra_claims or {})
        }
        
        refresh_payload = {
            "sub": subject,
            "iat": now,
            "exp": now + self.refresh_expire,
            "type": "refresh"
        }
        
        return TokenPair(
            access_token=jwt.encode(access_payload, self.secret, self.algorithm),
            refresh_token=jwt.encode(refresh_payload, self.secret, self.algorithm)
        )
    
    def decode(self, token: str, expected_type: str = "access") -> dict:
        try:
            payload = jwt.decode(token, self.secret, algorithms=[self.algorithm])
            if payload.get("type") != expected_type:
                raise ValueError(f"Expected {expected_type} token")
            return payload
        except jwt.ExpiredSignatureError:
            raise ValueError("Token expired")
        except jwt.InvalidTokenError:
            raise ValueError("Invalid token")
```

### 3.3 Google OAuth2
```python
# src/shared_libs/auth/google_oauth.py
import httpx
from dataclasses import dataclass

@dataclass
class GoogleUserInfo:
    google_id: str
    email: str
    name: str
    picture: Optional[str] = None
    email_verified: bool = False

class GoogleOAuthClient:
    AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
    TOKEN_URL = "https://oauth2.googleapis.com/token"
    USERINFO_URL = "https://www.googleapis.com/oauth2/v2/userinfo"
    
    def __init__(self, client_id: str, client_secret: str, redirect_uri: str):
        self.client_id = client_id
        self.client_secret = client_secret
        self.redirect_uri = redirect_uri
    
    def get_auth_url(self, state: Optional[str] = None) -> str:
        params = {
            "client_id": self.client_id,
            "redirect_uri": self.redirect_uri,
            "response_type": "code",
            "scope": "openid email profile",
            "access_type": "offline",
            "prompt": "consent"
        }
        if state:
            params["state"] = state
        query = "&".join(f"{k}={v}" for k, v in params.items())
        return f"{self.AUTH_URL}?{query}"
    
    async def exchange_code(self, code: str) -> dict:
        async with httpx.AsyncClient() as client:
            resp = await client.post(
                self.TOKEN_URL,
                data={
                    "code": code,
                    "client_id": self.client_id,
                    "client_secret": self.client_secret,
                    "redirect_uri": self.redirect_uri,
                    "grant_type": "authorization_code"
                }
            )
            resp.raise_for_status()
            return resp.json()
    
    async def get_user_info(self, access_token: str) -> GoogleUserInfo:
        async with httpx.AsyncClient() as client:
            resp = await client.get(
                self.USERINFO_URL,
                headers={"Authorization": f"Bearer {access_token}"}
            )
            resp.raise_for_status()
            data = resp.json()
            return GoogleUserInfo(
                google_id=data["id"],
                email=data["email"],
                name=data.get("name", ""),
                picture=data.get("picture"),
                email_verified=data.get("verified_email", False)
            )
```

### 3.4 API Auth Routes
```python
# src/api/presentation/routes/auth_routes.py
from fastapi import APIRouter, HTTPException, Depends
from src.shared_libs.auth.jwt_handler import JWTHandler
from src.shared_libs.auth.google_oauth import GoogleOAuthClient
from src.api.application.use_cases.login_user import LoginUserUseCase
from src.api.application.use_cases.google_auth import GoogleAuthUseCase

router = APIRouter(prefix="/auth", tags=["Authentication"])

@router.post("/login")
async def login_internal(
    email: str, 
    password: str,
    login_use_case: LoginUserUseCase = Depends()
):
    """Login with internal email/password"""
    user = await login_use_case.execute(email, password)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid credentials")
    
    jwt_handler = JWTHandler(secret=settings.JWT_SECRET)
    tokens = jwt_handler.create_pair(
        subject=str(user.id),
        extra_claims={"email": user.email, "auth_provider": "internal"}
    )
    return tokens

@router.get("/google")
async def google_login_url():
    """Returns URL for Google Login"""
    client = GoogleOAuthClient(
        client_id=settings.GOOGLE_CLIENT_ID,
        client_secret=settings.GOOGLE_CLIENT_SECRET,
        redirect_uri=settings.GOOGLE_REDIRECT_URI
    )
    return {"authorization_url": client.get_auth_url()}

@router.get("/google/callback")
async def google_callback(
    code: str,
    google_use_case: GoogleAuthUseCase = Depends()
):
    """Google OAuth Callback -> issues own JWT"""
    tokens = await google_use_case.execute(code)
    return tokens

@router.post("/refresh")
async def refresh_token(refresh_token: str):
    """Renews access token"""
    jwt_handler = JWTHandler(secret=settings.JWT_SECRET)
    payload = jwt_handler.decode(refresh_token, expected_type="refresh")
    
    # Issue new pair
    new_tokens = jwt_handler.create_pair(
        subject=payload["sub"],
        extra_claims={"refreshed": True}
    )
    return new_tokens
```

## 4. Observability Python Dashboard (No Prometheus)

### 4.1 Concept
Instead of Prometheus/Grafana, create a custom Python service (`src/dashboard/`) that reads physical logs in `logs/` and exposes metrics via API + Web UI.

```python
# src/dashboard/main.py
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse
import json
from pathlib import Path
from datetime import datetime, timedelta
import asyncio
from collections import defaultdict

app = FastAPI(title="Observability Dashboard")

# Serves static files (HTML/JS/CSS)
app.mount("/static", StaticFiles(directory="src/dashboard/static"), name="static")

class LogAnalyzer:
    def __init__(self, logs_dir: str = "logs"):
        self.logs_dir = Path(logs_dir)
        self.metrics_cache = {}
    
    async def analyze_service(self, service_name: str, hours: int = 24):
        """Analyzes recent logs for a service in the past N hours"""
        log_path = self.logs_dir / service_name / "app"
        if not log_path.exists():
            return {}
        
        cutoff = datetime.now() - timedelta(hours=hours)
        stats = {
            "total_requests": 0,
            "error_count": 0,
            "avg_duration": 0,
            "endpoints": defaultdict(int),
            "recent_errors": []
        }
        
        durations = []
        
        for log_file in log_path.glob("*.jsonl"):
            with open(log_file) as f:
                for line in f:
                    try:
                        entry = json.loads(line)
                        ts = datetime.fromisoformat(entry["timestamp"])
                        if ts < cutoff:
                            continue
                        
                        stats["total_requests"] += 1
                        
                        if entry["level"] == "ERROR":
                            stats["error_count"] += 1
                            stats["recent_errors"].append(entry)
                        
                        if entry.get("duration_ms"):
                            durations.append(entry["duration_ms"])
                        
                        # Group by endpoint
                        path = entry.get("context", {}).get("path", "unknown")
                        stats["endpoints"][path] += 1
                        
                    except json.JSONDecodeError:
                        continue
        
        if durations:
            stats["avg_duration"] = sum(durations) / len(durations)
            stats["p95_duration"] = sorted(durations)[int(len(durations) * 0.95)]
        
        stats["error_rate"] = stats["error_count"] / max(stats["total_requests"], 1)
        return stats

analyzer = LogAnalyzer()

@app.get("/api/metrics")
async def get_metrics(service: str = None, hours: int = 24):
    """Returns aggregated metrics from physical logs"""
    if service:
        return {service: await analyzer.analyze_service(service, hours)}
    
    # All services
    services = [d.name for d in analyzer.logs_dir.iterdir() if d.is_dir()]
    return {
        svc: await analyzer.analyze_service(svc, hours) 
        for svc in services
    }

@app.get("/api/services")
async def list_services():
    """Lists available services in logs"""
    return [d.name for d in analyzer.logs_dir.iterdir() if d.is_dir()]

@app.get("/api/logs")
async def query_logs(
    service: str, 
    level: str = None, 
    limit: int = 100,
    hours: int = 1
):
    """Queries physical logs (last hour by default)"""
    log_path = analyzer.logs_dir / service / "app"
    results = []
    cutoff = datetime.now() - timedelta(hours=hours)
    
    for log_file in sorted(log_path.glob("*.jsonl"), reverse=True):
        with open(log_file) as f:
            for line in f:
                try:
                    entry = json.loads(line)
                    ts = datetime.fromisoformat(entry["timestamp"])
                    if ts < cutoff:
                        continue
                    if level and entry["level"] != level:
                        continue
                    results.append(entry)
                    if len(results) >= limit:
                        break
                except:
                    continue
        if len(results) >= limit:
            break
    
    return results

@app.get("/", response_class=HTMLResponse)
async def dashboard_ui():
    """Web interface for the dashboard (simple HTML or React)"""
    return """
    <!DOCTYPE html>
    <html>
    <head>
        <title>Observability Dashboard</title>
        <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
        <style>
            body { font-family: Arial, sans-serif; margin: 20px; background: #f5f5f5; }
            .card { background: white; padding: 20px; margin: 10px 0; border-radius: 8px; box-shadow: 0 2px 4px rgba(0,0,0,0.1); }
            .metric { display: inline-block; margin: 10px 20px; }
            .error { color: #d32f2f; }
            .success { color: #388e3c; }
        </style>
    </head>
    <body>
        <h1>🔍 Observability Dashboard</h1>
        <div id="services"></div>
        
        <script>
            async function loadMetrics() {
                const resp = await fetch('/api/metrics?hours=1');
                const data = await resp.json();
                
                let html = '';
                for (const [service, metrics] of Object.entries(data)) {
                    html += `
                        <div class="card">
                            <h2>${service}</h2>
                            <div class="metric">
                                <strong>Requests:</strong> ${metrics.total_requests || 0}
                            </div>
                            <div class="metric">
                                <strong>Error Rate:</strong> 
                                <span class="${metrics.error_rate > 0.05 ? 'error' : 'success'}">
                                    ${((metrics.error_rate || 0) * 100).toFixed(2)}%
                                </span>
                            </div>
                            <div class="metric">
                                <strong>Avg Duration:</strong> ${(metrics.avg_duration || 0).toFixed(2)}ms
                            </div>
                            <div class="metric">
                                <strong>P95:</strong> ${(metrics.p95_duration || 0).toFixed(2)}ms
                            </div>
                        </div>
                    `;
                }
                document.getElementById('services').innerHTML = html;
            }
            
            loadMetrics();
            setInterval(loadMetrics, 30000); // Refresh every 30s
        </script>
    </body>
    </html>
    """
```

### 4.2 Dashboard Docker Compose
```yaml
  dashboard:
    build:
      context: ../
      dockerfile: deployment/services/dashboard/Dockerfile
    ports:
      - "${DASHBOARD_PORT:-8080}:8080"
    volumes:
      - ../logs:/app/logs:ro  # Read-only access to logs
    environment:
      - LOGS_PATH=/app/logs
    depends_on:
      - api
      - worker
```

### 4.3 Dashboard Features
- **Real-time metrics:** Reads JSONL logs and calculates error rates, avg latency, percentiles.
- **Log queries:** Interface to search logs by service, level, filtering by period.
- **Visual alerts:** Highlights services with an error rate > 5%.
- **Tracing:** Correlation ID tracing through logs.
- **No external dependencies:** Python only + physical file reading.

## 5. Updated Makefile
```makefile
# Infrastructure
up:
	docker-compose -f deployment/docker-compose.yml up -d

up-prod:
	docker-compose -f deployment/docker-compose.yml -f deployment/docker-compose.prod.yml up -d

down:
	docker-compose down

logs:
	docker-compose logs -f

# DB and Seeds
migrate:
	docker-compose exec api alembic upgrade head

seed-dev:
	python scripts/seed_runner.py --environment development

seed-test:
	python scripts/seed_runner.py --environment test

# Tests
test:
	pytest tests/ -v

test-unit:
	pytest tests/unit/ -v

test-e2e:
	pytest tests/e2e/ -v

test-functional:
	pytest tests/functional/ -v

# Dashboard
dashboard:
	docker-compose up dashboard

# Utils
shell-api:
	docker-compose exec api bash

shell-worker:
	docker-compose exec worker bash

clean:
	docker-compose down -v
	rm -rf logs/*
```

## 6. Validation Checklist v3.0
- [ ] PostgreSQL configured (never SQLite)
- [ ] Redis used only for caching/sessions
- [ ] RabbitMQ as Celery broker (never Redis for broker)
- [ ] Neo4j included if graph data exists
- [ ] Auth JWT implemented (access + refresh tokens)
- [ ] Google OAuth2 configured (client_id, secret, redirect)
- [ ] Python Dashboard created in `src/dashboard/`
- [ ] Prometheus/Grafana removed (do not use)
- [ ] Physical logs formatted in structured JSON
- [ ] Seeds for dev/test/e2e/functional implemented
- [ ] Module-by-module documentation at `docs/modules/`
