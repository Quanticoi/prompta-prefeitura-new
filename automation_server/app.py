from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from core import db
from core.jobs import LEGACY_JOBS as AUTOMATION_JOBS, LEGACY_JOBS_BY_ID as JOBS_BY_ID
from core.runner import run_job, run_job_async
from core.schedule_utils import DEFAULT_TIME_SLOTS, build_crons_from_schedule, infer_schedule_from_crons, normalize_time_slots
from core.scheduler import start_scheduler, sync_schedules
from core.settings import settings


app = FastAPI(title="Automation Server - Diarios", version="1.0.0")
templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
app.mount("/static", StaticFiles(directory=str(Path(__file__).parent / "static")), name="static")


def _format_iso(ts: str | None) -> str:
    if not ts:
        return "-"
    try:
        dt = datetime.fromisoformat(ts)
        local = dt.astimezone(ZoneInfo(settings.timezone_display))
        return local.strftime("%d/%m/%Y %H:%M:%S")
    except Exception:
        return ts


@app.on_event("startup")
def startup() -> None:
    db.init_db()
    if settings.embedded_scheduler_enabled:
        start_scheduler()


@app.get("/", response_class=HTMLResponse)
def dashboard(request: Request) -> HTMLResponse:
    runs = [dict(row) for row in db.list_runs(limit=30)]
    scheduler_rows = [dict(row) for row in db.list_scheduler_jobs()]
    scheduler_by_job = {row["job_id"]: dict(row) for row in scheduler_rows}
    latest_run_by_job: dict[str, dict] = {}

    for run in runs:
        run["started_at_fmt"] = _format_iso(run.get("started_at"))
        run["ended_at_fmt"] = _format_iso(run.get("ended_at"))
        latest_run_by_job.setdefault(run["job_id"], run)

    success_count = sum(1 for r in runs if r["status"] == "success")
    failed_count = sum(1 for r in runs if r["status"] == "failed")
    enabled_jobs = sum(1 for row in scheduler_rows if row.get("is_enabled", True))
    scheduled_next = sum(1 for row in scheduler_rows if row.get("is_enabled", True) and row.get("next_run_at"))
    jobs_overview = []

    for job in AUTOMATION_JOBS:
        scheduler_row = scheduler_by_job.get(job.job_id, {})
        latest_run = latest_run_by_job.get(job.job_id)
        is_enabled = bool(scheduler_row.get("is_enabled", True))
        next_run_at = scheduler_row.get("next_run_at")
        if latest_run:
            if latest_run["status"] == "success":
                operational_status = "ok"
                operational_label = "Ultima execucao com sucesso"
            else:
                operational_status = "attention"
                operational_label = "Ultima execucao falhou"
        elif is_enabled:
            operational_status = "idle"
            operational_label = "Aguardando primeira execucao"
        else:
            operational_status = "off"
            operational_label = "Agendamento desligado"

        jobs_overview.append(
            {
                "job_id": job.job_id,
                "name": job.name,
                "is_enabled": is_enabled,
                "next_run_fmt": _format_iso(next_run_at),
                "latest_run": latest_run,
                "operational_status": operational_status,
                "operational_label": operational_label,
            }
        )

    return templates.TemplateResponse(
        request,
        "dashboard.html",
        {
            "jobs": AUTOMATION_JOBS,
            "jobs_overview": jobs_overview,
            "runs": runs,
            "scheduler_rows": scheduler_rows,
            "success_count": success_count,
            "failed_count": failed_count,
            "total_runs": len(runs),
            "enabled_jobs": enabled_jobs,
            "scheduled_next": scheduled_next,
        },
    )


@app.get("/schedules", response_class=HTMLResponse)
def schedules(request: Request) -> HTMLResponse:
    rows = [dict(row) for row in db.list_scheduler_jobs()]
    for row in rows:
        row["is_enabled"] = bool(row.get("is_enabled", True))
        row["retry_enabled"] = bool(row.get("retry_enabled", True))
        row["retry_attempts"] = int(row.get("retry_attempts") or 3)
        row["retry_interval_minutes"] = int(row.get("retry_interval_minutes") or 5)
        row["next_run_fmt"] = _format_iso(row.get("next_run_at"))
        row["fallback_crons"] = row.get("fallback_crons") or "-"
        row["schedule_override_cron"] = row.get("schedule_override_cron") or ""
        row["schedule_mode"] = row.get("schedule_mode") or "weekdays"
        row["schedule_time_slots"] = row.get("schedule_time_slots") or ",".join(DEFAULT_TIME_SLOTS)
        row["schedule_weekday"] = row.get("schedule_weekday") or "1"
        raw_details = row.get("schedule_details") or "[]"
        try:
            schedule_slots = json.loads(raw_details)
        except Exception:
            schedule_slots = []

        if not isinstance(schedule_slots, list):
            schedule_slots = []

        for slot in schedule_slots:
            if isinstance(slot, dict):
                slot["next_run_fmt"] = _format_iso(slot.get("next_run_at"))
                cron_parts = str(slot.get("cron") or "").split()
                if len(cron_parts) == 5 and cron_parts[0].isdigit() and cron_parts[1].isdigit():
                    slot["time_label"] = f"{int(cron_parts[1]):02d}:{int(cron_parts[0]):02d}"
                else:
                    slot["time_label"] = str(slot.get("cron") or "-")
        row["schedule_slots"] = schedule_slots
        if not row.get("schedule_mode") or not row.get("schedule_time_slots"):
            inferred = infer_schedule_from_crons(
                [slot["cron"] for slot in schedule_slots if isinstance(slot, dict) and slot.get("cron")]
            )
            row["schedule_mode"] = inferred.mode
            row["schedule_weekday"] = inferred.weekday
            row["schedule_time_slots"] = ", ".join(inferred.time_slots or DEFAULT_TIME_SLOTS)
        else:
            row["schedule_time_slots"] = ", ".join(normalize_time_slots(row["schedule_time_slots"]))

    return templates.TemplateResponse(
        request,
        "schedules.html",
        {
            "rows": rows,
            "jobs": AUTOMATION_JOBS,
        },
    )


@app.post("/schedules/sync")
def sync_schedule_action() -> RedirectResponse:
    sync_schedules()
    return RedirectResponse(url="/schedules", status_code=303)


@app.post("/schedules/toggle")
def toggle_schedule_action(job_id: str = Form(...), enabled: int = Form(...)) -> RedirectResponse:
    if job_id not in JOBS_BY_ID:
        raise HTTPException(status_code=404, detail="Job nao encontrado")

    db.set_scheduler_enabled(job_id=job_id, is_enabled=bool(enabled))
    sync_schedules()
    return RedirectResponse(url="/schedules", status_code=303)


@app.post("/schedules/update")
def update_schedule_action(
    job_id: str = Form(...),
    mode: str = Form("weekdays"),
    time_slots: str = Form(",".join(DEFAULT_TIME_SLOTS)),
    weekday: str = Form("1"),
) -> RedirectResponse:
    if job_id not in JOBS_BY_ID:
        raise HTTPException(status_code=404, detail="Job nao encontrado")

    try:
        normalized_slots = normalize_time_slots(time_slots)
        if not normalized_slots:
            raise ValueError("Informe ao menos um horario")
        cron_expressions = build_crons_from_schedule(mode, normalized_slots, weekday)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    db.update_scheduler_preferences(
        job_id=job_id,
        schedule_override_cron=cron_expressions[0],
        schedule_mode=mode,
        schedule_time_slots=",".join(normalized_slots),
        schedule_weekday=weekday,
        retry_enabled=False,
        retry_attempts=0,
        retry_interval_minutes=5,
    )
    sync_schedules()
    return RedirectResponse(url="/schedules", status_code=303)


@app.get("/runs", response_class=HTMLResponse)
def runs_page(request: Request) -> HTMLResponse:
    runs = [dict(row) for row in db.list_runs(limit=200)]
    for run in runs:
        run["started_at_fmt"] = _format_iso(run.get("started_at"))
        run["ended_at_fmt"] = _format_iso(run.get("ended_at"))
    return templates.TemplateResponse(
        request,
        "runs.html",
        {
            "runs": runs,
            "jobs": AUTOMATION_JOBS,
        },
    )


@app.post("/runs/delete")
def delete_run_action(run_id: int = Form(...)) -> RedirectResponse:
    db.delete_run(run_id)
    return RedirectResponse(url="/runs", status_code=303)


@app.post("/runs/clear")
def clear_runs_action() -> RedirectResponse:
    db.clear_runs()
    return RedirectResponse(url="/runs", status_code=303)


@app.post("/runs/execute")
def run_manual(job_id: str = Form(...)) -> RedirectResponse:
    job = JOBS_BY_ID.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job nao encontrado")

    run_id = run_job_async(job, trigger_type="manual")
    return RedirectResponse(url=f"/runs/{run_id}", status_code=303)


@app.post("/runs/execute_test")
def run_test(job_id: str = Form(...)) -> RedirectResponse:
    """Disparo de teste: envia apenas para rui.lima@fsbholding.com.br."""
    job = JOBS_BY_ID.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job nao encontrado")

    run_id = run_job_async(job, trigger_type="test")
    return RedirectResponse(url=f"/runs/{run_id}", status_code=303)


@app.get("/runs/{run_id}", response_class=HTMLResponse)
def run_detail(request: Request, run_id: int) -> HTMLResponse:
    row = db.get_run(run_id)
    if not row:
        raise HTTPException(status_code=404, detail="Execucao nao encontrada")

    run = dict(row)
    run["started_at_fmt"] = _format_iso(run.get("started_at"))
    run["ended_at_fmt"] = _format_iso(run.get("ended_at"))

    log_text = ""
    log_file = run.get("log_file")
    if log_file and Path(log_file).exists():
        log_text = Path(log_file).read_text(encoding="utf-8", errors="replace")

    return templates.TemplateResponse(
        request,
        "run_detail.html",
        {
            "run": run,
            "log_text": log_text,
            "jobs": AUTOMATION_JOBS,
        },
    )


@app.get("/api/runs/{run_id}")
def run_status_api(run_id: int) -> JSONResponse:
    row = db.get_run(run_id)
    if not row:
        raise HTTPException(status_code=404, detail="Execucao nao encontrada")

    run = dict(row)
    run["started_at_fmt"] = _format_iso(run.get("started_at"))
    run["ended_at_fmt"] = _format_iso(run.get("ended_at"))
    log_text = ""
    log_file = run.get("log_file")
    if log_file and Path(log_file).exists():
        log_text = Path(log_file).read_text(encoding="utf-8", errors="replace")

    return JSONResponse({"run": run, "log_text": log_text})


@app.get("/recipients", response_class=HTMLResponse)
def recipients_page(request: Request, job_id: str = "") -> HTMLResponse:
    all_recipients = [dict(r) for r in db.list_recipients(job_id or None)]
    for r in all_recipients:
        r["created_at_fmt"] = _format_iso(str(r.get("created_at") or ""))
    return templates.TemplateResponse(
        request,
        "recipients.html",
        {
            "recipients": all_recipients,
            "jobs": AUTOMATION_JOBS,
            "selected_job": job_id,
        },
    )


@app.post("/recipients/add")
def add_recipient_action(
    job_id: str = Form(...),
    name: str = Form(...),
    email: str = Form(...),
    area: str = Form(""),
    list_number: int = Form(1),
) -> RedirectResponse:
    if job_id not in JOBS_BY_ID:
        raise HTTPException(status_code=404, detail="Job não encontrado")
    db.add_recipient(job_id, name.strip(), email.strip(), area.strip(), list_number)
    return RedirectResponse(url=f"/recipients?job_id={job_id}", status_code=303)


@app.post("/recipients/edit")
def edit_recipient_action(
    recipient_id: int = Form(...),
    job_id: str = Form(...),
    name: str = Form(...),
    email: str = Form(...),
    area: str = Form(""),
    list_number: int = Form(1),
) -> RedirectResponse:
    db.update_recipient(recipient_id, name.strip(), email.strip(), area.strip(), list_number)
    return RedirectResponse(url=f"/recipients?job_id={job_id}", status_code=303)


@app.post("/recipients/delete")
def delete_recipient_action(
    recipient_id: int = Form(...),
    job_id: str = Form(""),
) -> RedirectResponse:
    db.delete_recipient(recipient_id)
    return RedirectResponse(url=f"/recipients?job_id={job_id}", status_code=303)


@app.get("/api/recipients/{job_id}")
def get_recipients_api(job_id: str) -> JSONResponse:
    recipients = [dict(r) for r in db.list_recipients(job_id)]
    for r in recipients:
        r["created_at"] = str(r.get("created_at") or "")
    return JSONResponse({"recipients": recipients})


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
