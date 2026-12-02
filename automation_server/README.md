# Automation Server legado

Para acessar o painel atual e cadastrar a equipe, consulte [Como entrar no Prompta como root](dev/acesso-root.md).

Servidor de orquestracao para automacoes de diarios com arquitetura clean modular.

## Estrutura

- config/: configuracoes YAML
- deployment/: docker compose e Dockerfiles
- docs/: documentacao tecnica
- logs/: logs fisicos por servico
- scripts/: setup, migracao e seeds
- src/dashboard: monitoramento e interface web
- deployment/services/frontend: container frontend (Nginx reverse proxy)
- src/shared_libs: utilitarios e auth
- tests/: suites de teste

## Stack

- PostgreSQL (persistencia)
- FastAPI (dashboard e execucao de jobs)
- Nginx (frontend/reverse proxy)

## Subir localmente

1. Ajustar variaveis em .env
2. Instalar dependencias
3. Subir infraestrutura

```bash
pip install -r requirements.txt
docker compose -f deployment/docker-compose.yml up -d
```

Para producao, use o mesmo arquivo definindo `ENVIRONMENT=production` e `RESTART_POLICY=always` no ambiente antes de subir os containers.

## Ordem de subida e dependencias

O docker compose foi organizado com healthchecks e depends_on com condicao de saude:

- postgres -> dashboard -> frontend
- dashboard depende de postgres saudavel
- frontend depende de dashboard saudavel

Endpoint de acesso principal da UI:

- Frontend: http://localhost:8084

## Cadastro de destinatarios

- A aba `Cadastro` permite CRUD de destinatarios por automacao.
- O servidor injeta os destinatarios do banco em `AUTOMATION_RECIPIENTS_1` e `AUTOMATION_RECIPIENTS_2` na execucao dos scripts.
- Ao subir o servico, o banco recebe seed inicial com os destinatarios padrao legados (sem duplicar registros).

## Script de teste de email (dev)

- Arquivo: `dev/test_email_send.py`
- Le as credenciais de `automation_server/.env` (`GMAIL_USER` e `GMAIL_APP_PASSWORD`).
- Envia um email de teste para `rui.lima@gsbholding.com.br`.

Execucao:

```bash
python dev/test_email_send.py
```
