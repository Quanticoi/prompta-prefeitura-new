import os
import smtplib
import ssl
from email.message import EmailMessage
from uuid import NAMESPACE_URL, uuid5
from .knowledge import COLLECTION, DIMENSION, vectorize

from celery import Celery
from psycopg.types.json import Jsonb

from .db import event, transaction
from .catalog import ExcerptCatalog
from .editorial import build_report, QualityBlock
from .policies import digest, effective_recipients, PARSER_VERSION, validate_envelope
from .rules import PolicyConfig, evaluate
from .sources import collect, MissingEdition
from .topics import active_topics, match_topics, guard_report
from .tracing import trace, durable_trace, now, running_step

app = Celery("prompta", broker=os.environ.get("PRODUCT_BROKER_URL"))
app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    broker_transport_options={"confirm_publish": True},
    task_time_limit=1800,
)
app.conf.beat_schedule = {
    "journal-schedule": {
        "task": "prompta.tick",
        "schedule": 30.0,
        "options": {"queue": "schedule"},
    }
}


app.conf.beat_schedule["retention"] = {
    "task": "prompta.cleanup",
    "schedule": 3600.0,
    "options": {"queue": "schedule"},
}


@app.task(name="prompta.cleanup")
def cleanup_memory():
    from .settings_api import cleanup

    cleanup()


@app.task(name="prompta.tick")
def schedule_tick():
    from .settings_api import tick

    tick()


def save_object(key, data):
    from .objects import storage
    from botocore.exceptions import ClientError

    client = storage()
    try:
        client.create_bucket(Bucket="edicoes")
    except ClientError as exc:
        if exc.response["Error"]["Code"] not in (
            "BucketAlreadyOwnedByYou",
            "BucketAlreadyExists",
        ):
            raise
    client.put_object(Bucket="edicoes", Key=key, Body=data)


def stage(c, row, status, **details):
    c.execute("UPDATE runs SET status=%s WHERE id=%s", (status, row["id"]))
    event(c, status, journal=row["journal"], run=row["id"], **details)


def source(c, row):
    started = now()
    stage(c, row, "COLETANDO")
    c.commit()
    with running_step(row, "extracao", "Coleta"):
        manifest, acts = collect(row["journal"], row["edition"], save_object)
        if manifest["actual"] != row["edition"].isoformat():
            raise ValueError("Data efetiva divergente")
    trace(
        c,
        row,
        "coleta",
        "Coleta",
        "EDICAO_CONFIRMADA",
        outputs=[a["id"] for a in acts],
        evidence=[{"artifact": f["sha256"]} for f in manifest["files"]],
        started=started,
    )
    collected = now()
    stage(c, row, "FILTRANDO")
    c.commit()
    with running_step(row, "palavras_chave", "NLP"):
        candidates, excluded = select_candidates(row, acts)
    manifest.update(
        selected=len(candidates), excluded=excluded, parser_version=PARSER_VERSION
    )
    c.execute(
        "UPDATE runs SET actual=edition,manifest=%s,candidates=%s WHERE id=%s",
        (Jsonb(manifest), Jsonb(candidates), row["id"]),
    )
    c.execute("INSERT INTO outbox(run,topic) VALUES(%s,'editorial')", (row["id"],))
    trace(
        c,
        row,
        "selecao",
        "NLP",
        "POLITICA_APLICADA",
        inputs=[a["id"] for a in acts],
        outputs=[a["id"] for a in candidates],
        evidence=[{"policy": row["policy_hash"]}],
        started=collected,
    )


def select_candidates(row, acts):
    candidates = []
    excluded = []
    config = PolicyConfig.model_validate(row["config"])
    for act in acts:
        result = evaluate(row["journal"], row["rules"], config, act)
        if result["selected"]:
            scores = result.get("scores", {})
            category = max(scores, key=scores.get, default=None)
            candidates.append({**act, "category": category, "selection": result})
        else:
            excluded.append({"id": act["id"], "matches": result["matches"]})
    return candidates, excluded


def editorial(c, row, version):
    stage(c, row, "CATALOGANDO")
    c.commit()
    if version > 1:
        previous = c.execute(
            "SELECT reason FROM reports WHERE run=%s AND version=%s AND decision='rejeitar'",
            (row["id"], version - 1),
        ).fetchone()
        if not previous:
            raise QualityBlock("Correção sem versão anterior rejeitada")
        row["revision_reason"] = previous["reason"]
    topics = active_topics(c, row["journal"])
    candidates = []
    hits = []
    for act in row["candidates"]:
        hit = match_topics(act, topics)
        if hit:
            hits.append(hit)
        else:
            candidates.append(act)
    durable_trace(
        row,
        "restricoes",
        "NLP",
        "RESTRICOES_APLICADAS" if hits else "ELEGIVEIS",
        inputs=[a["id"] for a in row["candidates"]],
        outputs=[a["id"] for a in candidates],
        evidence=hits,
    )
    with ExcerptCatalog() as catalog:
        with running_step(row, "catalogacao", "Catálogo") as indexed:
            catalog.prepare()
            refs = catalog.write(row, row["candidates"])
            indexed.extend(r["id"] for parts in refs.values() for r in parts)
        with running_step(row, "leitura_trechos", "Catálogo"):
            candidates = catalog.read_selected(candidates, refs)
    if not candidates:
        durable_trace(row, "redacao.pulada", "Redação", "SEM_CANDIDATOS", inputs=[])
    uncertain = any(hit["code"] == "TOPIC_REVIEW_REQUIRED" for hit in hits)
    pending_reason = "Identidade do tema inconclusiva. Confira a evidência e refine a restrição antes de reprocessar."
    if hits and not candidates:
        if uncertain:
            raise QualityBlock(pending_reason)
        stage(c, row, "SEM_PAUTA")
        return

    def observe(step, actor, code, **details):
        durable_trace(row, step, actor, code, **details)

    def check_current():
        active = active_topics(c, row["journal"])
        if any(match_topics(act, active) for act in candidates):
            raise QualityBlock(
                "Restrição editorial alterada durante a redação. Reprocesse a edição."
            )

    row["observe"], row["check_current"] = observe, check_current
    row["destinations"] = effective_recipients(c, row["journal"], row["mode"])
    if not row["destinations"]:
        raise QualityBlock(
            "Nenhum usuário ativo com acesso a este diário para receber o boletim"
        )
    stage(c, row, "REDIGINDO")
    c.commit()
    with running_step(row, "geracao", "Redação"):
        artifact = build_report(row, candidates)
    if uncertain:
        raise QualityBlock(pending_reason)
    artifact["version"] = version
    validate_envelope(artifact, row["id"], version, row["mode"], row["destinations"])
    stage(c, row, "VALIDANDO")
    c.commit()
    with running_step(row, "conferencia", "Qualidade"):
        persist_report(c, row, version, candidates, artifact)


def persist_report(c, row, version, candidates, artifact):
    config = PolicyConfig.model_validate(row["config"])
    if config.max_items and len(artifact["items"]) > config.max_items:
        raise QualityBlock("Quantidade de pautas acima do limite publicado")
    if not config.allow_empty and not artifact["items"]:
        stage(c, row, "SEM_PAUTA")
        return
    findings = {
        "passed": True,
        "sources": len(row["manifest"]["files"]),
        "items": len(artifact["items"]),
    }
    if row["parent"]:
        c.execute(
            "SELECT version FROM reports WHERE run=%s ORDER BY version FOR UPDATE",
            (row["parent"],),
        ).fetchall()
    c.execute(
        "SELECT pg_advisory_xact_lock_shared(hashtextextended(%s,42))",
        (row["journal"],),
    )
    try:
        guard_report(c, row["journal"], artifact)
    except ValueError as exc:
        raise QualityBlock(str(exc)) from exc
    trace(
        c,
        row,
        "validacao",
        "Qualidade",
        "FONTES_E_COBERTURA_VALIDAS",
        inputs=[a["id"] for a in candidates],
        outputs=[e["id"] for item in artifact["items"] for e in item["evidence"]],
    )
    with running_step(row, "salvamento", "Persistência"):
        c.execute(
            "INSERT INTO reports(run,version,artifact,hash) VALUES(%s,%s,%s,%s)",
            (row["id"], version, Jsonb(artifact), digest(artifact)),
        )
        c.execute(
            "UPDATE runs SET findings=%s WHERE id=%s", (Jsonb(findings), row["id"])
        )
        stage(c, row, "EM_REVISAO")
        c.commit()


def approved(c, row, version):
    report = c.execute(
        """SELECT p.* FROM reports p JOIN runs r ON r.id=p.run WHERE p.run=%s
           AND p.version=%s AND r.status='APROVADO'""",
        (row["id"], version),
    ).fetchone()
    if (
        not report
        or report["decision"] != "aprovar"
        or not report["reviewer"]
        or not report["decided"]
        or row["status"] != "APROVADO"
        or digest(report["artifact"]) != report["hash"]
    ):
        raise ValueError("Versão sem aprovação válida")
    return report["artifact"]


class ReceiptSMTP(smtplib.SMTP):
    def data(self, msg):
        code, response = super().data(msg)
        self.receipt = f"{code} {response.decode('ascii',errors='replace')[:240]}"
        return code, response


def deliver(c, row, job):
    c.execute(
        "SELECT pg_advisory_lock_shared(hashtextextended(%s,42))", (row["journal"],)
    )
    artifact = approved(c, row, job["version"])
    if os.environ.get("PRODUCT_DELIVERY_PAUSED", "false").lower() == "true":
        raise ValueError("Entrega suspensa pela operação")
    if row["mode"] == "producao":
        c.execute("SELECT pg_advisory_lock_shared(7342342)")
    eligible = effective_recipients(c, row["journal"], row["mode"])
    validate_envelope(artifact, row["id"], job["version"], row["mode"], eligible)
    try:
        guard_report(c, row["journal"], artifact)
    except ValueError as exc:
        raise QualityBlock(str(exc)) from exc
    destinations = artifact["to"]
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = (
        artifact["subject"],
        artifact["from"],
        ", ".join(destinations),
    )
    msg["Message-ID"] = f"<{row['id']}.{job['version']}@prompta.invalid>"
    msg.set_content(artifact["text"])
    msg.add_alternative(artifact["html"], subtype="html")
    with ReceiptSMTP(
        os.environ["PRODUCT_SMTP_HOST"],
        int(os.environ["PRODUCT_SMTP_PORT"]),
        timeout=30,
    ) as smtp:
        if os.environ["PRODUCT_SMTP_HOST"] != "capture":
            smtp.starttls(context=ssl.create_default_context())
            smtp.login(
                os.environ["PRODUCT_SMTP_USER"], os.environ["PRODUCT_SMTP_PASSWORD"]
            )
        # Persistir a intenção antes do primeiro byte SMTP que possa entregar a mensagem.
        c.execute(
            "UPDATE outbox SET status='EM_ENVIO',receipt=%s,next_at=now()+interval '5 minutes' WHERE id=%s",
            (msg["Message-ID"], job["id"]),
        )
        c.commit()
        try:
            refused = smtp.send_message(
                msg, from_addr=artifact["from"], to_addrs=destinations
            )
            if refused:
                c.execute(
                    "UPDATE outbox SET receipt=%s WHERE id=%s",
                    (
                        f"{msg['Message-ID']} · recusados: {', '.join(refused)}",
                        job["id"],
                    ),
                )
                return "ACEITO_PARCIAL"
            c.execute(
                "UPDATE outbox SET receipt=%s WHERE id=%s",
                (str(msg["Message-ID"]) + " " + smtp.receipt, job["id"]),
            )
        except (
            smtplib.SMTPRecipientsRefused,
            smtplib.SMTPSenderRefused,
            smtplib.SMTPDataError,
        ):
            return "FALHA_CONFIRMADA"
        except (OSError, smtplib.SMTPException):
            return "RESULTADO_INCERTO"
    return "ACEITO_SMTP"


def index(c, row, version):
    from qdrant_client import QdrantClient, models

    artifact = approved(c, row, version)
    client = QdrantClient(url="http://qdrant:6333")
    collection = COLLECTION
    if not client.collection_exists(collection):
        client.create_collection(
            collection,
            vectors_config=models.VectorParams(
                size=DIMENSION, distance=models.Distance.COSINE
            ),
        )
    for i, item in enumerate(artifact["items"]):
        vector = vectorize(
            item["title"] + " " + item["summary"], query=False, run=row["id"]
        )
        payload = {
            "journal_id": row["journal"],
            "edition_date": row["edition"].isoformat(),
            "run": str(row["id"]),
            "version": version,
            "item": i,
            "mode": row["mode"],
            "visibility": "approved",
        }
        client.upsert(
            collection,
            points=[
                models.PointStruct(
                    id=str(uuid5(NAMESPACE_URL, f"{row['id']}/{version}/{i}")),
                    vector=vector,
                    payload=payload,
                )
            ],
            wait=True,
        )


@app.task(name="prompta.process", bind=True)
def process(self, job_id):
    with transaction() as c:
        # Session-level lock survives the pre-SMTP commit and releases on disconnect.
        if not c.execute("SELECT pg_try_advisory_lock(%s) AS ok", (job_id,)).fetchone()[
            "ok"
        ]:
            return
        job = c.execute(
            "SELECT * FROM outbox WHERE id=%s FOR UPDATE", (job_id,)
        ).fetchone()
        if (
            not job
            or job["status"] != "PENDENTE"
            or self.request.delivery_info["routing_key"] != job["topic"]
        ):
            return
        row = c.execute(
            """SELECT r.*,p.rules,p.config,j.name FROM runs r JOIN journals j ON r.journal=j.id
                    JOIN policies p ON p.journal=r.journal AND p.version=r.version WHERE r.id=%s""",
            (job["run"],),
        ).fetchone()
        c.execute("UPDATE outbox SET attempts=attempts+1 WHERE id=%s", (job_id,))
        row.update(_version=job["version"], _job=job_id, _attempt=job["attempts"] + 1)
        c.execute(
            """UPDATE agent_steps SET code='INTERROMPIDA' WHERE job=%s AND ended IS NULL
                     AND code='EM_ANDAMENTO' AND attempt<%s""",
            (job_id, row["_attempt"]),
        )
        started = now()
        trace(c, row, "inicio", job["topic"], "TENTATIVA_INICIADA", started=started)
        c.commit()
        status = "CONCLUIDO"
        try:
            if job["topic"] == "source":
                source(c, row)
            elif job["topic"] in ("editorial", "resume"):
                from .graph import advance

                c.execute(
                    "SELECT pg_advisory_lock(hashtextextended(%s,1))", (str(row["id"]),)
                )
                advance(
                    c, row, job["version"], editorial, resume=job["topic"] == "resume"
                )
            elif job["topic"] == "delivery":
                status = deliver(c, row, job)
            elif job["topic"] == "index":
                index(c, row, job["version"])
            else:
                raise ValueError("Fila desconhecida")
        except MissingEdition:
            c.rollback()
            stage(c, row, "SEM_EDICAO")
        except QualityBlock as exc:
            c.rollback()
            if job["topic"] == "delivery":
                status = "BLOQUEADO_EDITORIAL"
            stage(c, row, "BLOQUEADO_QUALIDADE", reason=str(exc))
            c.execute(
                "UPDATE runs SET findings=%s WHERE id=%s",
                (Jsonb({"passed": False, "reason": str(exc)}), row["id"]),
            )
        except Exception as exc:
            c.rollback()
            failure = type(exc).__name__
            trace(
                c,
                row,
                "erro",
                job["topic"],
                "FALHA_TECNICA",
                evidence=[{"error": failure}],
                started=started,
            )
            if isinstance(exc, ValueError) and type(exc) is ValueError:
                failure += ": " + str(exc)[:160]
            if getattr(exc, "response", None) is not None and hasattr(
                exc.response, "status_code"
            ):
                failure += " HTTP " + str(exc.response.status_code)
            current = c.execute(
                "SELECT status FROM outbox WHERE id=%s", (job_id,)
            ).fetchone()["status"]
            if current == "BLOQUEADO_EDITORIAL":
                status = current
            elif current == "EM_ENVIO":
                status = "RESULTADO_INCERTO"
            elif job["attempts"] < 2:
                c.execute(
                    "UPDATE outbox SET next_at=now()+interval '15 seconds' WHERE id=%s",
                    (job_id,),
                )
                event(
                    c,
                    "tentativa.falhou",
                    journal=row["journal"],
                    run=row["id"],
                    error=failure,
                    topic=job["topic"],
                )
                return
            else:
                status = "FALHA_CONFIRMADA"
                if job["topic"] in ("source", "editorial"):
                    stage(c, row, "FALHA_TECNICA")
                    c.execute(
                        "UPDATE runs SET failure=%s WHERE id=%s", (failure, row["id"])
                    )
        c.execute("UPDATE outbox SET status=%s WHERE id=%s", (status, job_id))
        trace(c, row, "fim", job["topic"], status, started=started)
        event(c, status, journal=row["journal"], run=row["id"], topic=job["topic"])
