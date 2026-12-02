import os
from contextlib import contextmanager
from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from core.workflow_parser import parse_workflow_cron
from .policies import SERVER, SOURCES, digest, inventory

PERMISSIONS = (
    "runs.read",
    "runs.create",
    "policies.write",
    "review.decide",
    "history.read",
    "audit.read",
    "users.manage",
    "topic.propose",
    "topic.manage",
    "roles.manage",
)


@contextmanager
def transaction():
    with psycopg.connect(
        os.environ["PRODUCT_DATABASE_URL"],
        row_factory=dict_row,
        options="-c search_path=prompta,pg_catalog",
        connect_timeout=5,
    ) as conn:
        yield conn


def event(conn, action, actor=None, journal=None, run=None, **details):
    conn.execute(
        "INSERT INTO events(action,actor,journal,run,detail) VALUES(%s,%s,%s,%s,%s)",
        (action, actor, journal, run, Jsonb(details)),
    )


def workflow_schedule(job):
    directory = SERVER / ".github/workflows"
    if not directory.is_dir():
        directory = SERVER.parent / ".github/workflows"
    path = directory / job.workflow_file
    return {
        "timezone": "UTC",
        "workflow": job.workflow_file,
        "workflow_present": path.is_file(),
        "cron": parse_workflow_cron(path, github_syntax=True).cron_expressions,
    }


def migrate():
    with transaction() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(7342341)")
        conn.execute(Path(__file__).with_name("schema.sql").read_text(encoding="utf8"))
        for role, perms in {
            "root": PERMISSIONS,
            "admin": (*PERMISSIONS[:5], "topic.propose", "topic.manage"),
            "leitor": ["history.read", "topic.propose"],
        }.items():
            conn.execute(
                "INSERT INTO roles(name,permissions) VALUES(%s,%s) ON CONFLICT DO NOTHING",
                (role, list(perms)),
            )
            for permission in ("topic.propose", "topic.manage"):
                if permission in perms:
                    conn.execute(
                        "UPDATE roles SET permissions=array_append(permissions,%s) WHERE name=%s AND NOT %s=ANY(permissions)",
                        (permission, role, permission),
                    )
        for job, rules, manifest in inventory():
            if manifest["errors"] or not rules:
                raise ValueError(f"{job.job_id}: {manifest}")
            schedule = {
                "enabled": False,
                "syntax": "posix",
                **workflow_schedule(job),
            }
            conn.execute(
                "INSERT INTO journals(id,name,source,schedule) VALUES(%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                (job.job_id, job.name, SOURCES[job.job_id], Jsonb(schedule)),
            )
            conn.execute(
                """INSERT INTO policies(journal,version,published,rules,manifest,hash)
                            VALUES(%s,1,true,%s,%s,%s) ON CONFLICT DO NOTHING""",
                (job.job_id, Jsonb(rules), Jsonb(manifest), digest(rules)),
            )

    from .graph import setup

    setup()
