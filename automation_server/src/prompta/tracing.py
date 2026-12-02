"""Traços operacionais persistentes. O contrato aceita contagens, IDs e evidência selecionada."""

from datetime import datetime, timezone
from contextlib import contextmanager
import re
from psycopg.types.json import Jsonb
from .db import transaction


def now():
    return datetime.now(timezone.utc)


def trace(
    c, row, step, actor, code, *, inputs=(), outputs=(), evidence=(), started=None
):
    allowed = {
        "artifact",
        "page",
        "publication",
        "code",
        "term",
        "revision",
        "policy",
        "topic",
        "error",
    }
    safe = []
    for item in evidence:
        entry = {k: v for k, v in item.items() if k in allowed}
        if entry.get("term"):
            entry["term"] = re.sub(
                r"[\w.+-]+@[\w.-]+\.[\w-]+|\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b",
                "[mascarado]",
                entry["term"],
            )
        safe.append(entry)
    c.execute(
        """INSERT INTO agent_steps(run,version,job,attempt,step,actor,code,inputs,outputs,evidence,started)
        VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
        ON CONFLICT(run,version,job,attempt,step) DO NOTHING""",
        (
            row["id"],
            row["_version"],
            row["_job"],
            row["_attempt"],
            step,
            actor,
            code,
            Jsonb(list(inputs)),
            Jsonb(list(outputs)),
            Jsonb(safe),
            started or now(),
        ),
    )


def durable_trace(row, *args, **kwargs):
    with transaction() as c:
        trace(c, row, *args, **kwargs)


@contextmanager
def running_step(row, step, actor):
    """Leitores veem o início mesmo enquanto o worker aguarda I/O."""
    with transaction() as c:
        step_id = c.execute(
            """INSERT INTO agent_steps(run,version,job,attempt,step,actor,code,inputs,outputs,evidence,started,ended)
            VALUES(%s,%s,%s,%s,%s,%s,'EM_ANDAMENTO','[]','[]','[]',clock_timestamp(),NULL)
            RETURNING id""",
            (row["id"], row["_version"], row["_job"], row["_attempt"], step, actor),
        ).fetchone()["id"]
    outcome = "CONCLUIDO"
    outputs = []
    try:
        yield outputs
    except Exception as exc:
        outcome = {
            "QualityBlock": "BLOQUEADO_QUALIDADE",
            "MissingEdition": "SEM_EDICAO",
        }.get(type(exc).__name__, "FALHA_TECNICA")
        raise
    finally:
        with transaction() as c:
            c.execute(
                """UPDATE agent_steps SET ended=clock_timestamp(),code=%s,outputs=%s WHERE id=%s""",
                (outcome, Jsonb(outputs), step_id),
            )
