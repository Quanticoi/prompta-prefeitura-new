from __future__ import annotations

import os
import subprocess
import sys
import threading
import traceback
from datetime import datetime, timezone
from pathlib import Path

from . import db
from .jobs import AutomationJob
from .settings import settings

SUCCESS_EMAIL_MARKERS = [
    "e-mail enviado com sucesso",
    "email enviado com sucesso",
    "server.sendmail",
]

FAIL_EMAIL_MARKERS = [
    "e-mail nao enviado",
    "email nao enviado",
    "erro ao enviar",
    "falha no envio",
    "falha ao enviar",
]


def infer_email_status(output: str, exit_code: int) -> str:
    text = output.lower()
    if any(marker in text for marker in SUCCESS_EMAIL_MARKERS):
        return "sucesso"
    if any(marker in text for marker in FAIL_EMAIL_MARKERS):
        return "falha"
    if exit_code != 0:
        return "falha"
    return "nao_identificado"


def build_failure_hint(stdout: str, stderr: str) -> str:
    for block in [stderr, stdout]:
        if not block:
            continue
        for line in block.splitlines():
            clean = line.strip()
            if clean:
                return clean[:280]
    return "Sem mensagem de erro detalhada"


def _insert_run_record(job: AutomationJob, trigger_type: str, started_at: datetime) -> int:
    return db.insert_run(
        {
            "job_id": job.job_id,
            "trigger_type": trigger_type,
            "status": "running",
            "started_at": started_at.isoformat(),
            "email_status": "nao_identificado",
            "summary": "Execucao iniciada",
        }
    )


def _execute_run(job: AutomationJob, trigger_type: str, run_id: int, started_at: datetime) -> int:
    job_folder = job.folder_path(settings.root_dir)
    script_path = job_folder / job.script
    log_name = f"{job.job_id}_{started_at.strftime('%Y%m%d_%H%M%S')}_{run_id}.log"
    log_path = settings.logs_dir / log_name

    env = os.environ.copy()
    env["PYTHONUNBUFFERED"] = "1"

    # Inject recipients from DB as env vars so scripts don't rely on hardcoded lists
    try:
        list1 = db.list_recipient_emails(job.job_id, 1)
        list2 = db.list_recipient_emails(job.job_id, 2)
        if list1:
            env["AUTOMATION_RECIPIENTS_1"] = ",".join(list1)
        if list2:
            env["AUTOMATION_RECIPIENTS_2"] = ",".join(list2)
    except Exception:
        pass  # DB unavailable — scripts fall back to hardcoded lists

    # Test mode: override recipients to send only to the developer
    if trigger_type == "test":
        _TEST_EMAIL = "rui.lima@fsbholding.com.br"
        env["TEST_MODE"] = "1"
        env["AUTOMATION_RECIPIENTS_1"] = _TEST_EMAIL
        env["AUTOMATION_RECIPIENTS_2"] = _TEST_EMAIL

    if not script_path.exists():
        ended_at = datetime.now(timezone.utc)
        db.update_run(
            run_id,
            {
                "status": "failed",
                "ended_at": ended_at.isoformat(),
                "duration_seconds": (ended_at - started_at).total_seconds(),
                "exit_code": -1,
                "email_status": "falha",
                "log_file": str(log_path),
                "summary": f"Script nao encontrado: {script_path}",
            },
        )
        log_path.write_text(f"Script nao encontrado: {script_path}\n", encoding="utf-8")
        return run_id

    command = [sys.executable, job.script]

    with log_path.open("w", encoding="utf-8", errors="replace") as log_file:
        log_file.write("[EXECUTION_CONTEXT]\n")
        log_file.write(f"started_at={started_at.isoformat()}\n")
        log_file.write(f"job_id={job.job_id}\n")
        log_file.write(f"trigger_type={trigger_type}\n")
        log_file.write(f"working_dir={job_folder}\n")
        log_file.write(f"script_path={script_path}\n")
        log_file.write(f"command={' '.join(command)}\n")
        log_file.write(f"python={sys.executable}\n")
        log_file.write("\n")

        try:
            process = subprocess.run(
                command,
                cwd=job_folder,
                capture_output=True,
                text=True,
                env=env,
                timeout=None,
            )
        except Exception as exc:
            ended_at = datetime.now(timezone.utc)
            duration = (ended_at - started_at).total_seconds()
            trace = traceback.format_exc()
            summary = f"Falha ao iniciar processo: {type(exc).__name__}: {exc}"

            log_file.write("[PROCESS_EXCEPTION]\n")
            log_file.write(summary + "\n")
            log_file.write(trace + "\n")
            log_file.write(f"[END] {ended_at.isoformat()}\n")

            db.update_run(
                run_id,
                {
                    "status": "failed",
                    "ended_at": ended_at.isoformat(),
                    "duration_seconds": duration,
                    "exit_code": -98,
                    "email_status": "falha",
                    "log_file": str(log_path),
                    "summary": summary,
                },
            )
            return run_id

        if process.stdout:
            log_file.write("[STDOUT]\n")
            log_file.write(process.stdout)
            log_file.write("\n")
        if process.stderr:
            log_file.write("[STDERR]\n")
            log_file.write(process.stderr)
            log_file.write("\n")

        ended_at = datetime.now(timezone.utc)
        duration = (ended_at - started_at).total_seconds()
        output_concat = f"{process.stdout}\n{process.stderr}"
        email_status = infer_email_status(output_concat, process.returncode)
        status = "success" if process.returncode == 0 else "failed"
        failure_hint = build_failure_hint(process.stdout, process.stderr)
        summary = (
            "Execucao finalizada com sucesso"
            if status == "success"
            else f"Falha (exit {process.returncode}): {failure_hint}"
        )

        log_file.write(f"\n[END] {ended_at.isoformat()}\n")
        log_file.write(f"[EXIT_CODE] {process.returncode}\n")
        log_file.write(f"[EMAIL_STATUS] {email_status}\n")
        log_file.write(f"[SUMMARY] {summary}\n")

    db.update_run(
        run_id,
        {
            "status": status,
            "ended_at": ended_at.isoformat(),
            "duration_seconds": duration,
            "exit_code": process.returncode,
            "email_status": email_status,
            "log_file": str(log_path),
            "summary": summary,
        },
    )

    return run_id


def run_job(job: AutomationJob, trigger_type: str = "manual") -> int:
    started_at = datetime.now(timezone.utc)
    run_id = _insert_run_record(job, trigger_type, started_at)
    return _execute_run(job, trigger_type, run_id, started_at)


def run_job_async(job: AutomationJob, trigger_type: str = "manual") -> int:
    started_at = datetime.now(timezone.utc)
    run_id = _insert_run_record(job, trigger_type, started_at)
    worker = threading.Thread(
        target=_execute_run,
        args=(job, trigger_type, run_id, started_at),
        daemon=True,
    )
    worker.start()
    return run_id
