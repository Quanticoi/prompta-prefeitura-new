from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


load_dotenv()


@dataclass(frozen=True)
class Settings:
    root_dir: Path
    workflow_dir: Path
    runtime_dir: Path
    logs_dir: Path
    database_url: str
    timezone_display: str
    host: str
    port: int
    embedded_scheduler_enabled: bool


AUTOMATION_SERVER_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = (
    AUTOMATION_SERVER_DIR.parent
    if (AUTOMATION_SERVER_DIR.parent / ".github").exists()
    else AUTOMATION_SERVER_DIR
)
RUNTIME_DIR = AUTOMATION_SERVER_DIR / "runtime"

settings = Settings(
    root_dir=AUTOMATION_SERVER_DIR,
    workflow_dir=REPO_ROOT / ".github" / "workflows",
    runtime_dir=RUNTIME_DIR,
    logs_dir=AUTOMATION_SERVER_DIR / "logs" / "dashboard",
    database_url=os.getenv("DATABASE_URL", "postgresql://app:secret@localhost:5432/automationdb"),
    timezone_display=os.getenv("AUTOMATION_UI_TIMEZONE", "America/Sao_Paulo"),
    host=os.getenv("AUTOMATION_SERVER_HOST", "127.0.0.1"),
    port=int(os.getenv("AUTOMATION_SERVER_PORT", "8010")),
    embedded_scheduler_enabled=os.getenv("ENABLE_EMBEDDED_SCHEDULER", "true").lower() in {"1", "true", "yes"},
)

settings.runtime_dir.mkdir(parents=True, exist_ok=True)
settings.logs_dir.mkdir(parents=True, exist_ok=True)
