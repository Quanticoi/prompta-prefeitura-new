from __future__ import annotations

from typing import Any

import psycopg
from psycopg.rows import dict_row

from .default_recipients import DEFAULT_RECIPIENTS
from .settings import settings


def get_connection() -> psycopg.Connection:
    return psycopg.connect(settings.database_url, row_factory=dict_row)


def init_db() -> None:
    with get_connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS execution_runs (
                id BIGSERIAL PRIMARY KEY,
                job_id TEXT NOT NULL,
                trigger_type TEXT NOT NULL,
                status TEXT NOT NULL,
                started_at TEXT NOT NULL,
                ended_at TEXT,
                duration_seconds REAL,
                exit_code INTEGER,
                email_status TEXT NOT NULL,
                log_file TEXT,
                summary TEXT
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS scheduler_jobs (
                job_id TEXT PRIMARY KEY,
                cron_expression TEXT,
                workflow_file TEXT,
                next_run_at TEXT,
                is_enabled BOOLEAN NOT NULL DEFAULT TRUE,
                fallback_crons TEXT,
                schedule_details TEXT,
                schedule_override_cron TEXT,
                schedule_mode TEXT,
                schedule_time_slots TEXT,
                schedule_weekday TEXT,
                retry_enabled BOOLEAN NOT NULL DEFAULT TRUE,
                retry_attempts INTEGER NOT NULL DEFAULT 3,
                retry_interval_minutes INTEGER NOT NULL DEFAULT 5
            )
            """
        )
        conn.execute("ALTER TABLE scheduler_jobs ADD COLUMN IF NOT EXISTS is_enabled BOOLEAN NOT NULL DEFAULT TRUE")
        conn.execute("ALTER TABLE scheduler_jobs ADD COLUMN IF NOT EXISTS fallback_crons TEXT")
        conn.execute("ALTER TABLE scheduler_jobs ADD COLUMN IF NOT EXISTS schedule_details TEXT")
        conn.execute("ALTER TABLE scheduler_jobs ADD COLUMN IF NOT EXISTS schedule_override_cron TEXT")
        conn.execute("ALTER TABLE scheduler_jobs ADD COLUMN IF NOT EXISTS schedule_mode TEXT")
        conn.execute("ALTER TABLE scheduler_jobs ADD COLUMN IF NOT EXISTS schedule_time_slots TEXT")
        conn.execute("ALTER TABLE scheduler_jobs ADD COLUMN IF NOT EXISTS schedule_weekday TEXT")
        conn.execute("ALTER TABLE scheduler_jobs ADD COLUMN IF NOT EXISTS retry_enabled BOOLEAN NOT NULL DEFAULT TRUE")
        conn.execute("ALTER TABLE scheduler_jobs ADD COLUMN IF NOT EXISTS retry_attempts INTEGER NOT NULL DEFAULT 3")
        conn.execute("ALTER TABLE scheduler_jobs ADD COLUMN IF NOT EXISTS retry_interval_minutes INTEGER NOT NULL DEFAULT 5")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS recipients (
                id BIGSERIAL PRIMARY KEY,
                job_id TEXT NOT NULL,
                name TEXT NOT NULL,
                email TEXT NOT NULL,
                area TEXT,
                list_number INTEGER NOT NULL DEFAULT 1,
                created_at TIMESTAMPTZ DEFAULT NOW()
            )
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_recipients_job_id ON recipients(job_id)")
        conn.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS idx_recipients_unique_job_email_list
            ON recipients(job_id, email, list_number)
            """
        )
        _seed_default_recipients(conn)
        conn.commit()


def _seed_default_recipients(conn: psycopg.Connection) -> None:
    for job_id, recipients in DEFAULT_RECIPIENTS.items():
        for recipient in recipients:
            conn.execute(
                """
                INSERT INTO recipients (job_id, name, email, area, list_number)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (job_id, email, list_number) DO NOTHING
                """,
                (
                    job_id,
                    str(recipient["name"]),
                    str(recipient["email"]),
                    str(recipient.get("area") or ""),
                    int(recipient.get("list_number") or 1),
                ),
            )


def insert_run(payload: dict[str, Any]) -> int:
    with get_connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO execution_runs (
                job_id, trigger_type, status, started_at, ended_at,
                duration_seconds, exit_code, email_status, log_file, summary
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (
                payload["job_id"],
                payload["trigger_type"],
                payload["status"],
                payload["started_at"],
                payload.get("ended_at"),
                payload.get("duration_seconds"),
                payload.get("exit_code"),
                payload["email_status"],
                payload.get("log_file"),
                payload.get("summary"),
            ),
        )
        row = cur.fetchone()
        conn.commit()
        if not row:
            raise RuntimeError("Falha ao inserir execution_run")
        return int(row["id"])


def update_run(run_id: int, payload: dict[str, Any]) -> None:
    with get_connection() as conn:
        conn.execute(
            """
            UPDATE execution_runs
            SET status = %s, ended_at = %s, duration_seconds = %s, exit_code = %s,
                email_status = %s, log_file = %s, summary = %s
            WHERE id = %s
            """,
            (
                payload["status"],
                payload.get("ended_at"),
                payload.get("duration_seconds"),
                payload.get("exit_code"),
                payload["email_status"],
                payload.get("log_file"),
                payload.get("summary"),
                run_id,
            ),
        )
        conn.commit()


def get_successful_run_today(job_id: str, tz: str = "America/Sao_Paulo") -> dict[str, Any] | None:
    """Retorna o run mais recente com status=success para job_id no dia de hoje (no timezone informado)."""
    from datetime import datetime, timezone as dt_timezone
    from zoneinfo import ZoneInfo

    now_local = datetime.now(ZoneInfo(tz))
    day_start_utc = now_local.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(dt_timezone.utc)
    day_end_utc = now_local.replace(hour=23, minute=59, second=59, microsecond=999999).astimezone(dt_timezone.utc)

    with get_connection() as conn:
        cur = conn.execute(
            """
            SELECT * FROM execution_runs
            WHERE job_id = %s
              AND status = 'success'
              AND started_at >= %s
              AND started_at <= %s
            ORDER BY id DESC
            LIMIT 1
            """,
            (job_id, day_start_utc.isoformat(), day_end_utc.isoformat()),
        )
        return cur.fetchone()


def list_runs(limit: int = 100) -> list[dict[str, Any]]:
    with get_connection() as conn:
        cur = conn.execute(
            """
            SELECT *
            FROM execution_runs
            ORDER BY id DESC
            LIMIT %s
            """,
            (limit,),
        )
        return list(cur.fetchall())


def get_run(run_id: int) -> dict[str, Any] | None:
    with get_connection() as conn:
        cur = conn.execute("SELECT * FROM execution_runs WHERE id = %s", (run_id,))
        return cur.fetchone()


def delete_run(run_id: int) -> None:
    with get_connection() as conn:
        conn.execute("DELETE FROM execution_runs WHERE id = %s", (run_id,))
        conn.commit()


def clear_runs() -> None:
    with get_connection() as conn:
        conn.execute("TRUNCATE TABLE execution_runs RESTART IDENTITY")
        conn.commit()


def upsert_scheduler_job(
    job_id: str,
    cron_expression: str,
    workflow_file: str,
    next_run_at: str | None,
    is_enabled: bool,
    fallback_crons: str,
    schedule_details: str,
    schedule_override_cron: str | None,
    schedule_mode: str | None,
    schedule_time_slots: str | None,
    schedule_weekday: str | None,
    retry_enabled: bool,
    retry_attempts: int,
    retry_interval_minutes: int,
) -> None:
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO scheduler_jobs (
                job_id, cron_expression, workflow_file, next_run_at,
                is_enabled, fallback_crons, schedule_details,
                schedule_override_cron, schedule_mode, schedule_time_slots, schedule_weekday,
                retry_enabled, retry_attempts, retry_interval_minutes
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT(job_id)
            DO UPDATE SET
                cron_expression = excluded.cron_expression,
                workflow_file = excluded.workflow_file,
                next_run_at = excluded.next_run_at,
                is_enabled = excluded.is_enabled,
                fallback_crons = excluded.fallback_crons,
                schedule_details = excluded.schedule_details,
                schedule_override_cron = excluded.schedule_override_cron,
                schedule_mode = excluded.schedule_mode,
                schedule_time_slots = excluded.schedule_time_slots,
                schedule_weekday = excluded.schedule_weekday,
                retry_enabled = excluded.retry_enabled,
                retry_attempts = excluded.retry_attempts,
                retry_interval_minutes = excluded.retry_interval_minutes
            """,
            (
                job_id,
                cron_expression,
                workflow_file,
                next_run_at,
                is_enabled,
                fallback_crons,
                schedule_details,
                schedule_override_cron,
                schedule_mode,
                schedule_time_slots,
                schedule_weekday,
                retry_enabled,
                retry_attempts,
                retry_interval_minutes,
            ),
        )
        conn.commit()


def list_scheduler_jobs() -> list[dict[str, Any]]:
    with get_connection() as conn:
        cur = conn.execute("SELECT * FROM scheduler_jobs ORDER BY job_id")
        return list(cur.fetchall())


def get_scheduler_job(job_id: str) -> dict[str, Any] | None:
    with get_connection() as conn:
        cur = conn.execute("SELECT * FROM scheduler_jobs WHERE job_id = %s", (job_id,))
        return cur.fetchone()


def set_scheduler_enabled(job_id: str, is_enabled: bool) -> None:
    with get_connection() as conn:
        conn.execute(
            """
            UPDATE scheduler_jobs
            SET is_enabled = %s
            WHERE job_id = %s
            """,
            (is_enabled, job_id),
        )
        conn.commit()


def update_scheduler_preferences(
    job_id: str,
    schedule_override_cron: str | None,
    schedule_mode: str | None,
    schedule_time_slots: str | None,
    schedule_weekday: str | None,
    retry_enabled: bool,
    retry_attempts: int,
    retry_interval_minutes: int,
) -> None:
    with get_connection() as conn:
        conn.execute(
            """
            UPDATE scheduler_jobs
            SET schedule_override_cron = %s,
                schedule_mode = %s,
                schedule_time_slots = %s,
                schedule_weekday = %s,
                retry_enabled = %s,
                retry_attempts = %s,
                retry_interval_minutes = %s
            WHERE job_id = %s
            """,
            (
                schedule_override_cron,
                schedule_mode,
                schedule_time_slots,
                schedule_weekday,
                retry_enabled,
                retry_attempts,
                retry_interval_minutes,
                job_id,
            ),
        )
        conn.commit()


# ─── RECIPIENTS ───────────────────────────────────────────────────────────────

def list_recipients(job_id: str | None = None) -> list[dict[str, Any]]:
    with get_connection() as conn:
        if job_id:
            cur = conn.execute(
                "SELECT * FROM recipients WHERE job_id = %s ORDER BY list_number, name",
                (job_id,),
            )
        else:
            cur = conn.execute("SELECT * FROM recipients ORDER BY job_id, list_number, name")
        return list(cur.fetchall())


def get_recipient(recipient_id: int) -> dict[str, Any] | None:
    with get_connection() as conn:
        cur = conn.execute("SELECT * FROM recipients WHERE id = %s", (recipient_id,))
        return cur.fetchone()


def add_recipient(job_id: str, name: str, email: str, area: str, list_number: int) -> int:
    with get_connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO recipients (job_id, name, email, area, list_number)
            VALUES (%s, %s, %s, %s, %s)
            RETURNING id
            """,
            (job_id, name, email, area or "", list_number),
        )
        row = cur.fetchone()
        conn.commit()
        return int(row["id"])


def update_recipient(recipient_id: int, name: str, email: str, area: str, list_number: int) -> None:
    with get_connection() as conn:
        conn.execute(
            """
            UPDATE recipients
            SET name = %s, email = %s, area = %s, list_number = %s
            WHERE id = %s
            """,
            (name, email, area or "", list_number, recipient_id),
        )
        conn.commit()


def delete_recipient(recipient_id: int) -> None:
    with get_connection() as conn:
        conn.execute("DELETE FROM recipients WHERE id = %s", (recipient_id,))
        conn.commit()


def list_recipient_emails(job_id: str, list_number: int) -> list[str]:
    with get_connection() as conn:
        cur = conn.execute(
            "SELECT email FROM recipients WHERE job_id = %s AND list_number = %s ORDER BY name",
            (job_id, list_number),
        )
        return [row["email"] for row in cur.fetchall()]
