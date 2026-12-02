from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml


@dataclass(frozen=True)
class WorkflowInfo:
    cron_expressions: list[str]



def parse_workflow_cron(workflow_path: Path, *, github_syntax: bool = False) -> WorkflowInfo:
    if not workflow_path.exists():
        return WorkflowInfo(cron_expressions=[])

    try:
        content = yaml.safe_load(workflow_path.read_text(encoding="utf-8")) or {}
    except Exception:
        return WorkflowInfo(cron_expressions=[])

    # GitHub uses YAML 1.2. PyYAML's safe loader reads an unquoted "on" as True.
    on_block = content.get("on", content.get(True, {}) if github_syntax else {})
    if isinstance(on_block, list):
        return WorkflowInfo(cron_expressions=[])

    schedule = []
    if isinstance(on_block, dict):
        schedule = on_block.get("schedule", []) or []

    cron_list: list[str] = []
    for item in schedule:
        if isinstance(item, dict) and item.get("cron"):
            cron_list.append(str(item["cron"]).strip())

    return WorkflowInfo(cron_expressions=cron_list)
