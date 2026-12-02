from __future__ import annotations

import json
import logging
from datetime import datetime
from zoneinfo import ZoneInfo

from apscheduler.events import EVENT_JOB_ERROR, EVENT_JOB_EXECUTED, EVENT_JOB_MISSED, JobExecutionEvent
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from . import db
from .jobs import LEGACY_JOBS as AUTOMATION_JOBS
from .runner import run_job
from .schedule_utils import DEFAULT_TIME_SLOTS, build_crons_from_schedule, infer_schedule_from_crons, normalize_time_slots
from .settings import settings
from .workflow_parser import parse_workflow_cron

logger = logging.getLogger(__name__)

scheduler = BackgroundScheduler(
    timezone="UTC",
    job_defaults={
        "coalesce": True,
        "max_instances": 1,
        "misfire_grace_time": 15 * 60,
    },
)


def _log_scheduler_event(event: JobExecutionEvent) -> None:
    if event.code == EVENT_JOB_EXECUTED:
        logger.info("[SCHEDULER] job executado: %s", event.job_id)
    elif event.code == EVENT_JOB_MISSED:
        logger.warning("[SCHEDULER] job perdido por misfire: %s scheduled=%s", event.job_id, event.scheduled_run_time)
    elif event.code == EVENT_JOB_ERROR:
        logger.exception("[SCHEDULER] job com erro: %s", event.job_id, exc_info=event.exception)


scheduler.add_listener(_log_scheduler_event, EVENT_JOB_EXECUTED | EVENT_JOB_ERROR | EVENT_JOB_MISSED)


def _schedule_job(job_id: str, slot_index: int = 0, total_slots: int = 1) -> None:
    from .jobs import JOBS_BY_ID

    job = JOBS_BY_ID[job_id]
    logger.info("[SCHEDULER] disparando %s slot %d/%d", job_id, slot_index + 1, total_slots)

    # Idempotência: se já executou com sucesso hoje, pula (manual ou outro slot anterior)
    existing_success = db.get_successful_run_today(job_id, tz=settings.timezone_display)
    if existing_success:
        logger.info(
            "[CIRCUIT_BREAKER] %s slot %d/%d ignorado — ja executado com sucesso hoje (run_id=%s)",
            job_id,
            slot_index + 1,
            total_slots,
            existing_success.get("id"),
        )
        return

    run_id = run_job(job, trigger_type="scheduled")

    # Se era o último slot e ainda falhou: falha definitiva do dia
    if slot_index == total_slots - 1:
        run = db.get_run(run_id)
        if run and run.get("status") == "failed":
            logger.warning(
                "[CIRCUIT_BREAKER] %s falhou em todos os %d slots do dia — falha definitiva",
                job_id,
                total_slots,
            )
        return

    # Slot intermediário que falhou: apenas loga, próximo slot tentará novamente
    run = db.get_run(run_id)
    if run and run.get("status") == "failed":
        logger.info(
            "[CIRCUIT_BREAKER] %s slot %d/%d falhou — aguardando proximo slot (%d/%d)",
            job_id,
            slot_index + 1,
            total_slots,
            slot_index + 2,
            total_slots,
        )


def sync_schedules() -> None:
    scheduler.remove_all_jobs()
    logger.info("[SCHEDULER] sincronizando agendamentos")

    for job in AUTOMATION_JOBS:
        workflow_path = settings.workflow_dir / job.workflow_file
        workflow = parse_workflow_cron(workflow_path)
        existing = db.get_scheduler_job(job.job_id)

        if existing and existing.get("schedule_mode") and existing.get("schedule_time_slots"):
            schedule_mode = str(existing.get("schedule_mode") or "weekdays")
            schedule_weekday = str(existing.get("schedule_weekday") or "1")
            time_slots = normalize_time_slots(existing.get("schedule_time_slots"))
            cron_expressions = build_crons_from_schedule(schedule_mode, time_slots, schedule_weekday)
        elif existing and existing.get("schedule_override_cron"):
            inferred = infer_schedule_from_crons([str(existing.get("schedule_override_cron"))])
            schedule_mode = inferred.mode
            schedule_weekday = inferred.weekday
            time_slots = inferred.time_slots or DEFAULT_TIME_SLOTS.copy()
            cron_expressions = inferred.cron_expressions
        else:
            inferred = infer_schedule_from_crons(workflow.cron_expressions)
            schedule_mode = inferred.mode
            schedule_weekday = inferred.weekday
            time_slots = inferred.time_slots or DEFAULT_TIME_SLOTS.copy()
            cron_expressions = inferred.cron_expressions

        primary_cron = cron_expressions[0] if cron_expressions else "sem_cron"
        fallback_crons = ", ".join(cron_expressions[1:]) if len(cron_expressions) > 1 else "-"
        next_run_text = None
        schedule_slots: list[dict[str, str | None]] = []
        next_runs = []

        is_enabled = bool(existing["is_enabled"]) if existing else job.default_enabled
        retry_enabled = bool(existing["retry_enabled"]) if existing and "retry_enabled" in existing else True
        retry_attempts = int(existing["retry_attempts"]) if existing and existing.get("retry_attempts") is not None else 3
        retry_interval_minutes = (
            int(existing["retry_interval_minutes"])
            if existing and existing.get("retry_interval_minutes") is not None
            else 5
        )

        for idx, cron_expr in enumerate(cron_expressions):
            parts = cron_expr.split()
            if len(parts) != 5:
                schedule_slots.append(
                    {
                        "slot": f"fallback_{idx}" if idx > 0 else "principal",
                        "cron": cron_expr,
                        "next_run_at": None,
                    }
                )
                continue

            trigger = CronTrigger.from_crontab(cron_expr, timezone=settings.timezone_display)
            scheduler_job_id = f"{job.job_id}_{idx}"
            if is_enabled:
                scheduler.add_job(
                    _schedule_job,
                    trigger=trigger,
                    args=[job.job_id, idx, len(cron_expressions)],
                    id=scheduler_job_id,
                    replace_existing=True,
                )
                logger.info("[SCHEDULER] job carregado: %s cron=%s", scheduler_job_id, cron_expr)

            next_run = trigger.get_next_fire_time(None, datetime.now(ZoneInfo("UTC")))
            next_run_iso = next_run.isoformat() if next_run else None
            schedule_slots.append(
                {
                    "slot": f"fallback_{idx}" if idx > 0 else "principal",
                    "cron": cron_expr,
                    "next_run_at": next_run_iso,
                }
            )
            if next_run:
                next_runs.append(next_run)

        if next_runs:
            next_run_text = min(next_runs).isoformat()

        db.upsert_scheduler_job(
            job.job_id,
            cron_expression=primary_cron,
            workflow_file=job.workflow_file,
            next_run_at=next_run_text,
            is_enabled=is_enabled,
            fallback_crons=fallback_crons,
            schedule_details=json.dumps(schedule_slots, ensure_ascii=False),
            schedule_override_cron=primary_cron if cron_expressions else None,
            schedule_mode=schedule_mode,
            schedule_time_slots=",".join(time_slots),
            schedule_weekday=schedule_weekday,
            retry_enabled=retry_enabled,
            retry_attempts=retry_attempts,
            retry_interval_minutes=retry_interval_minutes,
        )


def start_scheduler() -> None:
    if not scheduler.running:
        sync_schedules()
        scheduler.start()
        logger.info("[SCHEDULER] iniciado com %d jobs", len(scheduler.get_jobs()))
    else:
        logger.info("[SCHEDULER] ja estava em execucao com %d jobs", len(scheduler.get_jobs()))
