from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from celery.schedules import crontab
from fastapi import APIRouter, Depends, Header, HTTPException
from psycopg.types.json import Jsonb
from pydantic import Field, field_validator

from core.jobs import JOBS_BY_ID
from .db import transaction, event, workflow_schedule
from .identity import Input, require, principal
from .policies import installation_mode, effective_recipients

router = APIRouter(prefix="/api/v1")


def cron_parts(expression):
    minute, hour, day, month, weekday = expression.split()
    return crontab(
        minute=minute,
        hour=hour,
        day_of_week=weekday,
        day_of_month=day,
        month_of_year=month,
    )


class Schedule(Input):
    cron: list[str] = Field(max_length=12)
    enabled: bool = False
    timezone: str = "America/Sao_Paulo"

    @field_validator("timezone")
    @classmethod
    def valid_zone(cls, v):
        try:
            ZoneInfo(v)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("Fuso desconhecido") from exc
        return v

    @field_validator("cron")
    @classmethod
    def valid_cron(cls, expressions):
        for expression in expressions:
            try:
                cron_parts(expression)
            except Exception as exc:
                raise ValueError("Expressão cron inválida") from exc
        return expressions


@router.get("/journals/{journal}/schedules")
def schedule(journal: str, user=Depends(principal)):
    require(user, "policies.write", journal)
    with transaction() as c:
        row = c.execute(
            "SELECT schedule FROM journals WHERE id=%s", (journal,)
        ).fetchone()
        if not row:
            raise HTTPException(404, "Diário indisponível")
        return row["schedule"]


@router.put("/journals/{journal}/schedules")
def save_schedule(
    journal: str, body: Schedule, if_match: int = Header(ge=0), user=Depends(principal)
):
    require(user, "policies.write", journal)
    if body.enabled and not body.cron:
        raise HTTPException(422, "Informe ao menos um horário")
    if body.enabled:
        require(user, "runs.create", journal)
    with transaction() as c:
        data = {
            **body.model_dump(),
            "revision": if_match + 1,
            "owner": str(user["id"]),
            "syntax": "posix",
        }
        row = c.execute(
            """UPDATE journals SET schedule=%s WHERE id=%s AND
                coalesce((schedule->>'revision')::int,0)=%s RETURNING id""",
            (Jsonb(data), journal, if_match),
        ).fetchone()
        if not row:
            raise HTTPException(409, "Agenda alterada")
        event(c, "schedule.update", user["id"], journal, enabled=body.enabled)
        return data


@router.get("/journals/{journal}/schedules/workflow")
def read_workflow_schedule(journal: str, user=Depends(principal)):
    require(user, "policies.write", journal)
    job = JOBS_BY_ID.get(journal)
    if not job:
        raise HTTPException(404, "Diário indisponível")
    source = workflow_schedule(job)
    if not source["cron"]:
        raise HTTPException(
            404,
            "Este diário não tem horários definidos no workflow. Configure os dias e horários no painel.",
        )
    return source


class Recipients(Input):
    addresses: list[str] = Field(max_length=200)

    @field_validator("addresses")
    @classmethod
    def addresses_ok(cls, addresses):
        import re

        if any(
            not re.fullmatch(r"[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+", a)
            for a in addresses
        ):
            raise ValueError("Endereço inválido")
        return list(dict.fromkeys(a.lower() for a in addresses))


@router.get("/journals/{journal}/recipients")
def recipients(journal: str, user=Depends(principal)):
    require(user, "policies.write", journal)
    with transaction() as c:
        row = c.execute(
            "SELECT recipients,recipient_version FROM journals WHERE id=%s", (journal,)
        ).fetchone()
        if not row:
            raise HTTPException(404, "Diário indisponível")
        return {
            **row,
            "effective": {
                "to": effective_recipients(c, journal, installation_mode()),
                "cc": [],
                "bcc": [],
            },
        }


@router.put("/journals/{journal}/recipients")
def set_recipients(
    journal: str,
    body: Recipients,
    if_match: int = Header(ge=0),
    user=Depends(principal),
):
    require(user, "policies.write", journal)
    with transaction() as c:
        row = c.execute(
            """UPDATE journals SET recipients=%s,recipient_version=recipient_version+1
                WHERE id=%s AND recipient_version=%s RETURNING recipient_version""",
            (body.addresses, journal, if_match),
        ).fetchone()
        if not row:
            raise HTTPException(409, "Destinatários alterados")
        event(c, "recipients.update", user["id"], journal, count=len(body.addresses))
        return {
            **row,
            "effective": {
                "to": effective_recipients(c, journal, installation_mode()),
                "cc": [],
                "bcc": [],
            },
        }


def tick():
    from .api import enqueue, Batch

    with transaction() as c:
        now = c.execute(
            "SELECT date_trunc('minute',clock_timestamp()) AS t"
        ).fetchone()["t"]
        for j in c.execute("""SELECT id,schedule FROM journals WHERE (schedule->>'enabled')::boolean
                              OR (schedule ? 'revision' AND schedule->>'revision' IS DISTINCT FROM schedule->>'applied_revision')
                            ORDER BY id FOR UPDATE SKIP LOCKED""").fetchall():
            plan = j["schedule"]
            if (
                plan.get("revision") is not None
                and plan.get("applied_revision") != plan["revision"]
            ):
                c.execute(
                    """UPDATE journals SET schedule=schedule || jsonb_build_object(
                    'applied_revision', schedule->'revision', 'applied_at', clock_timestamp()) WHERE id=%s""",
                    (j["id"],),
                )
            if not plan["enabled"]:
                continue
            local = now.astimezone(ZoneInfo(plan["timezone"]))

            def matches(expr):
                cron = cron_parts(expr)
                return (
                    local.minute in cron.minute
                    and local.hour in cron.hour
                    and local.day in cron.day_of_month
                    and local.month in cron.month_of_year
                    and local.isoweekday() % 7 in cron.day_of_week
                )

            if not any(matches(expr) for expr in plan["cron"]):
                continue
            user = c.execute(
                "SELECT u.*,r.permissions FROM users u JOIN roles r ON r.name=u.role WHERE id=%s AND active",
                (plan.get("owner"),),
            ).fetchone()
            if (
                user
                and "runs.create" in user["permissions"]
                and (user["role"] == "root" or j["id"] in user["scopes"])
            ):
                enqueue(
                    c,
                    Batch(
                        journal_ids=[j["id"]],
                        edition_date=now.astimezone(
                            ZoneInfo("America/Sao_Paulo")
                        ).date(),
                        mode=installation_mode(),
                    ),
                    "schedule-" + j["id"] + "-" + now.isoformat(),
                    user,
                    trigger_type="agenda",
                )


def cleanup():
    with transaction() as c:
        c.execute("DELETE FROM conversations WHERE expires<now()")
        c.execute("DELETE FROM sessions WHERE expires<now()")
        rows = c.execute("""UPDATE runs r SET candidates=NULL WHERE status='APROVADO' AND candidates IS NOT NULL
            AND manifest IS NOT NULL AND EXISTS (SELECT 1 FROM reports p WHERE p.run=r.id AND decision='aprovar'
            AND decided<now()-interval '72 hours' AND p.artifact ? 'items')
            AND NOT EXISTS (SELECT 1 FROM outbox o WHERE o.run=r.id AND o.status IN ('PENDENTE','EM_ENVIO','RESULTADO_INCERTO'))
            RETURNING id,journal""").fetchall()
        for r in rows:
            c.execute("DELETE FROM model_outputs WHERE run=%s", (r["id"],))
            event(c, "candidates.expire", journal=r["journal"], run=r["id"])
