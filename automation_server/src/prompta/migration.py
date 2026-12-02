"""Reconcilia as tabelas públicas de uma cópia restaurada com o schema do produto."""

import secrets

from psycopg.types.json import Jsonb
from .db import event, transaction
from .identity import password_hash

TABLES = (
    "execution_runs",
    "scheduler_jobs",
    "recipients",
    "recipient_seeds",
    "platform_users",
)


def legacy_schedule(record):
    from celery.schedules import crontab_parser
    from core.schedule_utils import build_crons_from_schedule, normalize_time_slots
    import os

    mode = record.get("schedule_mode")
    slots = record.get("schedule_time_slots")
    crons = (
        build_crons_from_schedule(
            mode,
            normalize_time_slots(slots),
            str(record.get("schedule_weekday") or "1"),
        )
        if mode in ("daily", "weekdays", "weekly") and slots
        else [record.get("schedule_override_cron") or record.get("cron_expression")]
    )
    converted = []
    for cron in crons:
        if not cron or cron == "sem_cron":
            continue
        minute, hour, dom, month, dow = cron.split()
        if dow != "*":
            for i, name in enumerate(("mon", "tue", "wed", "thu", "fri", "sat", "sun")):
                dow = dow.lower().replace(name, str(i))
            days = crontab_parser(7).parse(dow)
            dow = ",".join(str((i + 1) % 7) for i in sorted(days))
        converted.append(" ".join((minute, hour, dom, month, dow)))
    return {
        "legacy": record,
        "enabled": False,
        "syntax": "posix",
        "timezone": os.getenv("LEGACY_TIMEZONE", "America/Sao_Paulo"),
        "cron": converted,
    }


def import_legacy():
    summary = {}
    with transaction() as c:
        c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        c.execute("SELECT pg_advisory_xact_lock(7342341)")
        for table in TABLES:
            if not c.execute(
                "SELECT to_regclass(%s) AS rel", ("public." + table,)
            ).fetchone()["rel"]:
                summary[table] = {"source": "ausente"}
                continue
            count = 0
            imported = 0
            # Excluir hashes e textos operacionais livres antes de trazer o registro à aplicação.
            for row in c.execute(f"""SELECT to_jsonb(t)-ARRAY['password_hash','summary','log_file'] AS data
                                    FROM public.{table} AS t"""):
                record = row["data"]
                legacy_id = str(record.get("id", record.get("job_id")))
                inserted = c.execute(
                    """INSERT INTO legacy_records(entity,legacy_id,data) VALUES(%s,%s,%s)
                                   ON CONFLICT DO NOTHING RETURNING legacy_id""",
                    (table, legacy_id, Jsonb(record)),
                ).fetchone()
                count += 1
                if not inserted:
                    continue
                imported += 1
                journal = record.get("job_id")
                if table == "platform_users":
                    # Exigir revisão explícita de escopo e redefinição antes de ativar.
                    target = c.execute(
                        """INSERT INTO users(email,name,password,role,scopes,active)
                           VALUES(%s,%s,%s,'leitor','{}',false) ON CONFLICT(email) DO NOTHING RETURNING id""",
                        (
                            record["email"].strip().lower(),
                            record["name"],
                            password_hash(secrets.token_urlsafe(40)),
                        ),
                    ).fetchone()
                    if target:
                        c.execute(
                            "UPDATE legacy_records SET target_id=%s WHERE entity=%s AND legacy_id=%s",
                            (str(target["id"]), table, legacy_id),
                        )
                elif table == "scheduler_jobs":
                    c.execute(
                        """UPDATE journals SET schedule=schedule || %s::jsonb WHERE id=%s""",
                        (Jsonb(legacy_schedule(record)), journal),
                    )
                elif table == "recipients":
                    c.execute(
                        """UPDATE journals SET recipients=array_append(recipients,%s)
                            WHERE id=%s AND NOT (%s=ANY(recipients))""",
                        (record["email"], journal, record["email"]),
                    )
            mapped = c.execute(
                "SELECT count(*) AS n FROM legacy_records WHERE entity=%s", (table,)
            ).fetchone()["n"]
            summary[table] = {"before": count, "inserted": imported, "mapped": mapped}
        event(c, "legacy.reconcile", summary=summary)
    return summary
