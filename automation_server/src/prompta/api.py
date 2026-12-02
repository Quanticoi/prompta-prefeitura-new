from datetime import date, datetime
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo

import psycopg
from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import JSONResponse
from psycopg.types.json import Jsonb
from pydantic import Field, field_validator

from .db import event, transaction
from .identity import Input, principal, require, router
from .knowledge import router as history_router
from .settings_api import router as settings_router
from .topics import guard_report, router as topics_router
from .policies import (
    PILOT,
    PARSER_VERSION,
    digest,
    normalize,
    validate_envelope,
    effective_recipients,
    installation_mode,
)
from .rules import PolicyConfig, Controls, evaluate

app = FastAPI(
    title="Prompta · Diários oficiais",
    version="1.0",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
    redoc_url=None,
)
app.include_router(router, prefix="/api/v1")
app.include_router(history_router)
app.include_router(settings_router)
app.include_router(topics_router)
api = APIRouter(prefix="/api/v1")


@app.exception_handler(psycopg.errors.UniqueViolation)
def duplicate(request, exc):
    return JSONResponse(status_code=409, content={"detail": "Registro já existe"})


@app.get("/health/live")
def live():
    return {"status": "ok"}


@app.get("/health/ready")
def ready():
    with transaction() as c:
        count = c.execute("SELECT count(*) AS n FROM journals").fetchone()["n"]
    if count != 8:
        raise HTTPException(503, "Migração pendente")
    return {"journals": count}


@api.get("/journals")
def journals(user=Depends(principal)):
    with transaction() as c:
        rows = c.execute(
            """SELECT j.id,j.name,j.source,j.schedule->'enabled' AS scheduled,p.version,p.hash FROM journals j JOIN LATERAL
          (SELECT version,hash FROM policies WHERE journal=j.id AND published ORDER BY version DESC LIMIT 1) p
          ON true WHERE %s OR id=ANY(%s) ORDER BY name""",
            (user["role"] == "root", user["scopes"]),
        ).fetchall()
        if "runs.create" in user["permissions"]:
            for row in rows:
                row["recipients"] = effective_recipients(
                    c, row["id"], installation_mode()
                )
        return rows


class Rule(Input):
    id: str = Field(min_length=1, max_length=100)
    term: str = Field(min_length=1, max_length=200)
    weight: float = Field(ge=-1000, le=1000, allow_inf_nan=False)
    category: str = Field(min_length=1, max_length=256)
    context: list[str] = Field(default_factory=list, max_length=8)

    @field_validator("term")
    @classmethod
    def valid_term(cls, value):
        if not normalize(value):
            raise ValueError("Termo vazio")
        return value


class RuleSet(Input):
    rules: list[Rule] = Field(max_length=5000)
    config: PolicyConfig = Field(default_factory=PolicyConfig)

    @field_validator("rules")
    @classmethod
    def unique_ids(cls, rows):
        if len({r.id for r in rows}) != len(rows):
            raise ValueError("IDs de regra repetidos")
        return rows


class Sample(RuleSet):
    text: str = Field(min_length=1, max_length=100000)


@api.get("/journals/{journal}/policies")
def policies(journal: str, user=Depends(principal)):
    require(user, "policies.write", journal)
    with transaction() as c:
        return c.execute(
            "SELECT * FROM policies WHERE journal=%s ORDER BY version DESC", (journal,)
        ).fetchall()


@api.post("/journals/{journal}/policies/simulate")
def simulate(journal: str, body: Sample, user=Depends(principal)):
    require(user, "policies.write", journal)
    return evaluate(
        journal, [r.model_dump() for r in body.rules], body.config, {"text": body.text}
    )


@api.post("/journals/{journal}/policies", status_code=201)
def draft(
    journal: str, body: RuleSet, if_match: int = Header(gt=0), user=Depends(principal)
):
    require(user, "policies.write", journal)
    rules = [r.model_dump() for r in body.rules]
    with transaction() as c:
        if not c.execute(
            "SELECT id FROM journals WHERE id=%s FOR UPDATE", (journal,)
        ).fetchone():
            raise HTTPException(404, "Diário indisponível")
        last = c.execute(
            "SELECT max(version) AS v FROM policies WHERE journal=%s", (journal,)
        ).fetchone()["v"]
        if last != if_match:
            raise HTTPException(409, "Política alterada")
        config = body.config.model_dump()
        checksum = digest({"rules": rules, "config": config})
        c.execute(
            """INSERT INTO policies(journal,version,published,rules,manifest,hash,config)
                  VALUES(%s,%s,false,%s,%s,%s,%s)""",
            (
                journal,
                last + 1,
                Jsonb(rules),
                Jsonb({"parent": last}),
                checksum,
                Jsonb(config),
            ),
        )
        event(c, "policy.draft", user["id"], journal, version=last + 1)
        return {"version": last + 1, "hash": checksum}


@api.post("/journals/{journal}/policies/{version}/publish")
def publish(
    journal: str, version: int, if_match: str = Header(), user=Depends(principal)
):
    require(user, "policies.write", journal)
    with transaction() as c:
        c.execute("SELECT id FROM journals WHERE id=%s FOR UPDATE", (journal,))
        row = c.execute(
            """UPDATE policies SET published=true WHERE journal=%s AND version=%s AND hash=%s
                      AND NOT published AND version=(SELECT max(version) FROM policies WHERE journal=%s)
                      RETURNING version,hash""",
            (journal, version, if_match, journal),
        ).fetchone()
        if not row:
            raise HTTPException(409, "Rascunho divergente")
        event(c, "policy.publish", user["id"], journal, **row)
        return row


class Batch(Input):
    journal_ids: list[str] = Field(min_length=1, max_length=8)
    edition_date: date
    mode: Literal["homologacao", "producao"]

    @field_validator("edition_date")
    @classmethod
    def past(cls, value):
        if value > datetime.now(ZoneInfo("America/Sao_Paulo")).date():
            raise ValueError("A edição está no futuro")
        return value

    @field_validator("journal_ids")
    @classmethod
    def distinct(cls, value):
        if len(set(value)) != len(value):
            raise ValueError("Diário repetido")
        return sorted(value)


def enqueue(c, body, key, user, parent=None, *, trigger_type="manual"):
    if body.mode == "producao" and installation_mode() != "producao":
        raise HTTPException(409, "Esta instalação permite apenas homologação")
    for journal in body.journal_ids:
        require(user, "runs.create", journal)
    fingerprint = digest([body.model_dump(mode="json"), str(parent)])
    row = c.execute(
        """INSERT INTO batches(owner_id,key,fingerprint) VALUES(%s,%s,%s)
                  ON CONFLICT(owner_id,key) DO NOTHING RETURNING id""",
        (user["id"], key, fingerprint),
    ).fetchone()
    if row:
        for journal in body.journal_ids:
            run = c.execute(
                """INSERT INTO runs(batch,journal,edition,mode,version,policy_hash,parent,trigger_type)
              SELECT %s,journal,%s,%s,version,hash,%s,%s FROM policies WHERE journal=%s AND published
              ORDER BY version DESC LIMIT 1 RETURNING id""",
                (
                    row["id"],
                    body.edition_date,
                    body.mode,
                    parent,
                    trigger_type,
                    journal,
                ),
            ).fetchone()
            if not run:
                raise HTTPException(422, "Diário sem política publicada")
            copied = None
            if parent:
                copied = c.execute(
                    """UPDATE runs child SET actual=p.actual,manifest=p.manifest,candidates=p.candidates
                    FROM runs p WHERE child.id=%s AND p.id=child.parent AND p.actual=child.edition
                    AND p.journal=child.journal AND p.policy_hash=child.policy_hash AND p.candidates IS NOT NULL
                    AND p.manifest->>'parser_version'=%s AND p.status IN ('BLOQUEADO_QUALIDADE','REJEITADO') RETURNING child.id""",
                    (run["id"], PARSER_VERSION),
                ).fetchone()
            c.execute(
                "INSERT INTO outbox(run,topic) VALUES(%s,%s)",
                (run["id"], "editorial" if copied else "source"),
            )
            event(c, "SOLICITADO", user["id"], journal, run["id"])
            if copied:
                event(
                    c,
                    "manifest.reused",
                    user["id"],
                    journal,
                    run["id"],
                    parent=str(parent),
                )
    else:
        row = c.execute(
            "SELECT id,fingerprint FROM batches WHERE owner_id=%s AND key=%s",
            (user["id"], key),
        ).fetchone()
        if row["fingerprint"] != fingerprint:
            raise HTTPException(409, "Chave utilizada com outro pedido")
    return {
        "id": row["id"],
        "runs": c.execute(
            "SELECT id,journal FROM runs WHERE batch=%s ORDER BY journal", (row["id"],)
        ).fetchall(),
        "url": f"/api/v1/run-batches/{row['id']}",
        **({"to": [PILOT]} if body.mode == "homologacao" else {}),
        "mode": body.mode,
    }


@api.post("/run-batches", status_code=202)
def batch(
    body: Batch,
    idempotency_key: str = Header(min_length=1, max_length=128),
    user=Depends(principal),
):
    with transaction() as c:
        return enqueue(c, body, idempotency_key, user)


@api.get("/run-batches/{batch_id}")
def read_batch(batch_id: UUID, user=Depends(principal)):
    require(user, "runs.read")
    with transaction() as c:
        rows = c.execute(
            """SELECT id,journal,edition,actual,status,failure,mode,version FROM runs WHERE batch=%s
                       AND (%s OR journal=ANY(%s)) ORDER BY journal""",
            (batch_id, user["role"] == "root", user["scopes"]),
        ).fetchall()
        if not rows:
            raise HTTPException(404, "Lote indisponível")
        return {"id": batch_id, "runs": rows}


def get_run(c, run, user, perm):
    row = c.execute("SELECT * FROM runs WHERE id=%s", (run,)).fetchone()
    if not row:
        raise HTTPException(404, "Recurso indisponível")
    require(user, perm, row["journal"])
    return row


@api.get("/runs")
def runs(
    edition: date | None = None,
    executed: date | None = None,
    journal: str | None = None,
    status: str | None = None,
    offset: int = Query(0, ge=0),
    user=Depends(principal),
):
    require(user, "runs.read")
    with transaction() as c:
        return c.execute(
            """SELECT id,journal,edition,actual,status,version,created,failure FROM runs
            WHERE (%s OR journal=ANY(%s)) AND (%s::date IS NULL OR edition=%s)
            AND (%s::date IS NULL OR (created AT TIME ZONE 'America/Sao_Paulo')::date=%s)
            AND (%s::text IS NULL OR journal=%s) AND (%s::text IS NULL OR status=%s)
            ORDER BY created DESC,id LIMIT 100 OFFSET %s""",
            (
                user["role"] == "root",
                user["scopes"],
                edition,
                edition,
                executed,
                executed,
                journal,
                journal,
                status,
                status,
                offset,
            ),
        ).fetchall()


@api.get("/runs/{run}")
def detail(run: UUID, user=Depends(principal)):
    with transaction() as c:
        row = get_run(c, run, user, "runs.read")
        row["report_version"] = c.execute(
            "SELECT max(version) AS v FROM reports WHERE run=%s", (run,)
        ).fetchone()["v"]
        row["events"] = c.execute(
            "SELECT at,action,detail FROM events WHERE run=%s ORDER BY id", (run,)
        ).fetchall()
        row["jobs"] = c.execute(
            "SELECT topic,status,attempts,receipt FROM outbox WHERE run=%s ORDER BY id",
            (run,),
        ).fetchall()
        return row


@api.get("/runs/{run}/artifacts/{checksum}")
def artifact(run: UUID, checksum: str, user=Depends(principal)):
    from fastapi.responses import StreamingResponse
    from .objects import storage

    with transaction() as c:
        access = c.execute(
            "SELECT journal,status,manifest FROM runs WHERE id=%s", (run,)
        ).fetchone()
        if not access:
            raise HTTPException(404, "Arquivo indisponível")
        require(
            user,
            "history.read" if access["status"] == "APROVADO" else "runs.read",
            access["journal"],
        )
        files = (access["manifest"] or {}).get("files", [])
        if not any(f["sha256"] == checksum for f in files):
            raise HTTPException(404, "Arquivo indisponível")
        event(c, "artifact.read", user["id"], access["journal"], run, sha256=checksum)
    try:
        body = storage().get_object(Bucket="edicoes", Key=checksum)["Body"]
    except Exception as exc:
        raise HTTPException(503, "Acervo indisponível") from exc

    def chunks():
        try:
            yield from body.iter_chunks(chunk_size=65536)
        finally:
            body.close()

    return StreamingResponse(
        chunks(),
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": f'attachment; filename="{checksum}"',
            "Cache-Control": "private, no-store",
        },
    )


@api.get("/runs/{run}/agent-steps")
def agent_steps(run: UUID, user=Depends(principal), compact: bool = False):
    with transaction() as c:
        row = get_run(c, run, user, "runs.read")
        steps = c.execute(
            """SELECT id,version,agent_version,attempt,step,actor,code,started,ended,
                jsonb_array_length(outputs) AS output_count,
                CASE WHEN %s THEN '[]'::jsonb ELSE inputs END AS inputs,
                CASE WHEN %s THEN '[]'::jsonb ELSE outputs END AS outputs,
                CASE WHEN %s THEN '[]'::jsonb ELSE evidence END AS evidence
                FROM agent_steps WHERE run=%s ORDER BY id""",
            (compact, compact, compact, run),
        ).fetchall()
        calls = c.execute(
            "SELECT agent,model,started,ended,result,input_tokens,output_tokens FROM model_calls WHERE run=%s ORDER BY started",
            (run,),
        ).fetchall()
        people = c.execute(
            "SELECT p.version,p.decision,p.decided,u.name FROM reports p JOIN users u ON u.id=p.reviewer WHERE p.run=%s ORDER BY p.decided",
            (run,),
        ).fetchall()
        duration = c.execute(
            """SELECT SUM(EXTRACT(EPOCH FROM (stop-start))) AS seconds FROM (
              SELECT MIN(s.started) FILTER (WHERE s.step='inicio') AS start,
                COALESCE(MAX(s.ended) FILTER (WHERE s.step IN ('fim','erro')),
                  CASE WHEN s.attempt=j.attempts AND j.status='PENDENTE'
                       THEN clock_timestamp() ELSE MAX(s.ended) END) AS stop
              FROM agent_steps s JOIN outbox j ON j.id=s.job
              WHERE s.run=%s AND j.topic IN ('source','editorial')
              GROUP BY j.id,s.attempt) attempts""",
            (run,),
        ).fetchone()["seconds"]
        return {
            "journal": row["journal"],
            "run": run,
            "edition": row["edition"],
            "status": row["status"],
            "created": row["created"],
            "trigger_type": row["trigger_type"],
            "processing_seconds": float(duration) if duration is not None else None,
            "failure": row["failure"] or (row["findings"] or {}).get("reason"),
            "steps": steps,
            "calls": calls,
            "decisions": people,
        }


@api.post("/runs/{run}/reprocess", status_code=202)
def reprocess(
    run: UUID,
    idempotency_key: str = Header(min_length=1, max_length=128),
    user=Depends(principal),
):
    with transaction() as c:
        row = get_run(c, run, user, "runs.create")
        return enqueue(
            c,
            Batch(
                journal_ids=[row["journal"]],
                edition_date=row["edition"],
                mode=row["mode"],
            ),
            idempotency_key,
            user,
            run,
        )


@api.get("/reviews")
def reviews(user=Depends(principal)):
    require(user, "review.decide")
    with transaction() as c:
        return c.execute(
            """SELECT r.id,r.journal,r.edition,p.version,p.hash FROM reports p JOIN runs r ON r.id=p.run
            WHERE r.status='EM_REVISAO' AND decision IS NULL AND (%s OR r.journal=ANY(%s))
            AND NOT EXISTS (SELECT 1 FROM runs child JOIN reports newer ON newer.run=child.id WHERE child.parent=r.id)
            ORDER BY r.created""",
            (user["role"] == "root", user["scopes"]),
        ).fetchall()


@api.get("/reports/{run}/versions/{version}/preview")
def preview(run: UUID, version: int, user=Depends(principal)):
    with transaction() as c:
        row = c.execute(
            """SELECT p.*,r.mode,r.journal,r.findings,jsonb_build_object('files',r.manifest->'files') AS manifest FROM reports p JOIN runs r ON r.id=p.run WHERE run=%s AND p.version=%s""",
            (run, version),
        ).fetchone()
        if not row:
            raise HTTPException(404, "Versão indisponível")
        require(
            user,
            "history.read" if row["decision"] == "aprovar" else "review.decide",
            row["journal"],
        )
        try:
            validate_envelope(row["artifact"], run, version, row["mode"])
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        return row


class Decision(Input):
    decision: Literal["aprovar", "rejeitar"]
    expected_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    reason: str = Field(default="", max_length=2000)


@api.post("/reports/{run}/versions/{version}/decisions")
def decide(run: UUID, version: int, body: Decision, user=Depends(principal)):
    if body.decision == "rejeitar" and not body.reason.strip():
        raise HTTPException(422, "Informe o motivo da rejeição")
    with transaction() as c:
        row = get_run(c, run, user, "review.decide")
        c.execute(
            "SELECT pg_advisory_xact_lock_shared(hashtextextended(%s,42))",
            (row["journal"],),
        )
        report = c.execute(
            "SELECT * FROM reports WHERE run=%s AND version=%s FOR UPDATE",
            (run, version),
        ).fetchone()
        if not report:
            raise HTTPException(404, "Versão indisponível")
        if (
            report["hash"] != body.expected_hash
            or digest(report["artifact"]) != body.expected_hash
        ):
            raise HTTPException(409, "Prévia divergente")
        if report["decision"]:
            if (report["decision"], report["reason"], report["reviewer"]) == (
                body.decision,
                body.reason,
                user["id"],
            ):
                return {"decision": body.decision}
            raise HTTPException(409, "Decisão já registrada")
        if body.decision == "aprovar":
            try:
                eligible = effective_recipients(c, row["journal"], row["mode"])
                validate_envelope(
                    report["artifact"], run, version, row["mode"], eligible
                )
                guard_report(c, row["journal"], report["artifact"])
            except ValueError as exc:
                raise HTTPException(409, str(exc)) from exc
        if (
            row["status"] != "EM_REVISAO"
            or not row["findings"]
            or not row["findings"]["passed"]
        ):
            raise HTTPException(409, "Versão fora da revisão")
        if c.execute(
            "SELECT 1 FROM runs child JOIN reports newer ON newer.run=child.id WHERE child.parent=%s",
            (run,),
        ).fetchone():
            raise HTTPException(409, "Um reprocessamento já produziu uma nova prévia")
        c.execute(
            "UPDATE reports SET decision=%s,reason=%s,reviewer=%s,decided=now() WHERE run=%s AND version=%s",
            (body.decision, body.reason, user["id"], run, version),
        )
        approved = body.decision == "aprovar"
        status = "APROVADO" if approved else "REJEITADO"
        c.execute("UPDATE runs SET status=%s WHERE id=%s", (status, run))
        event(
            c,
            status,
            user["id"],
            row["journal"],
            run,
            hash=body.expected_hash,
            version=version,
        )
        c.execute(
            "INSERT INTO outbox(run,version,topic) VALUES(%s,%s,'resume')",
            (run, version),
        )
        if approved:
            for topic in ("delivery", "index"):
                c.execute(
                    "INSERT INTO outbox(run,version,topic) VALUES(%s,%s,%s)",
                    (run, version, topic),
                )
        return {"decision": body.decision}


@api.post("/reports/{run}/versions/{version}/revise", status_code=202)
def revise(run: UUID, version: int, user=Depends(principal)):
    with transaction() as c:
        row = get_run(c, run, user, "runs.create")
        report = c.execute(
            "SELECT decision,reason FROM reports WHERE run=%s AND version=%s FOR UPDATE",
            (run, version),
        ).fetchone()
        if (
            not report
            or report["decision"] != "rejeitar"
            or row["status"] != "REJEITADO"
        ):
            raise HTTPException(409, "Somente uma versão rejeitada pode ser corrigida")
        c.execute(
            "INSERT INTO outbox(run,version,topic) VALUES(%s,%s,'editorial')",
            (run, version + 1),
        )
        c.execute("UPDATE runs SET status='REDIGINDO' WHERE id=%s", (run,))
        event(c, "review.revise", user["id"], row["journal"], run, version=version + 1)
        return {"run": run, "version": version + 1}


@api.get("/history/search")
def history(
    q: str = Query("", max_length=300),
    mode: Literal["homologacao", "producao"] = "producao",
    journal: str | None = None,
    start: date | None = None,
    end: date | None = None,
    user=Depends(principal),
):
    require(user, "history.read")
    with transaction() as c:
        return c.execute(
            """SELECT r.id,r.journal,r.edition,p.version,p.artifact->'items' AS items FROM reports p
            JOIN current_reports current ON current.run=p.run AND current.version=p.version JOIN runs r ON r.id=p.run WHERE p.decision='aprovar' AND (%s OR r.journal=ANY(%s))
            AND r.mode=%s AND (%s::text IS NULL OR journal=%s) AND (%s::date IS NULL OR edition>=%s)
            AND (%s::date IS NULL OR edition<=%s) AND strpos(lower(p.artifact->>'text'),lower(%s))>0
            ORDER BY edition DESC,r.created DESC LIMIT 50""",
            (
                user["role"] == "root",
                user["scopes"],
                mode,
                journal,
                journal,
                start,
                start,
                end,
                end,
                q,
            ),
        ).fetchall()


@api.get("/audit/events")
def audit(user=Depends(principal)):
    require(user, "audit.read")
    with transaction() as c:
        return c.execute(
            "SELECT * FROM events WHERE %s OR journal=ANY(%s) ORDER BY id DESC LIMIT 200",
            (user["role"] == "root", user["scopes"]),
        ).fetchall()


@api.get("/usage")
def usage(user=Depends(principal)):
    require(user, "runs.read")
    with transaction() as c:
        return c.execute(
            """SELECT m.*,r.journal FROM model_calls m JOIN runs r ON m.run=r.id
            WHERE %s OR journal=ANY(%s) ORDER BY started DESC LIMIT 200""",
            (user["role"] == "root", user["scopes"]),
        ).fetchall()


@api.get("/guardrails")
def guardrails(user=Depends(principal)):
    require(user, "policies.write")
    with transaction() as c:
        return c.execute(
            "SELECT * FROM global_guardrails ORDER BY version DESC LIMIT 1"
        ).fetchone()


@api.put("/guardrails")
def change_guardrails(
    body: Controls, if_match: int = Header(gt=0), user=Depends(principal)
):
    if user["role"] != "root":
        raise HTTPException(403, "Administração global necessária")
    with transaction() as c:
        c.execute("SELECT pg_advisory_xact_lock(7342343)")
        version = c.execute(
            "SELECT max(version) AS v FROM global_guardrails"
        ).fetchone()["v"]
        if version != if_match:
            raise HTTPException(409, "Política global alterada")
        c.execute(
            "INSERT INTO global_guardrails VALUES(%s,%s)",
            (version + 1, Jsonb(body.model_dump())),
        )
        event(c, "guardrails.publish", user["id"], version=version + 1)
        return {"version": version + 1, "controls": body.model_dump()}


@api.get("/index/jobs")
def index_jobs(user=Depends(principal)):
    require(user, "runs.read")
    with transaction() as c:
        return c.execute(
            """SELECT o.run,r.journal,r.edition,o.version,o.status,o.attempts FROM outbox o
            JOIN runs r ON r.id=o.run WHERE topic='index' AND (%s OR r.journal=ANY(%s)) ORDER BY o.id DESC LIMIT 200""",
            (user["role"] == "root", user["scopes"]),
        ).fetchall()


@api.get("/overview")
def overview(user=Depends(principal)):
    require(user, "runs.read")
    with transaction() as c:
        scope = (user["role"] == "root", user["scopes"])
        return {
            "states": c.execute(
                """SELECT status,count(*) AS count FROM runs
            WHERE %s OR journal=ANY(%s) GROUP BY status ORDER BY status""",
                scope,
            ).fetchall(),
            "usage": c.execute(
                """SELECT sum(input_tokens) AS input,sum(output_tokens) AS output,count(*) AS calls
            FROM model_calls m JOIN runs r ON m.run=r.id WHERE %s OR journal=ANY(%s)""",
                scope,
            ).fetchone(),
        }


app.include_router(api)
