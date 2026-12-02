from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class AutomationJob:
    job_id: str
    name: str
    folder: str
    script: str
    requirements: str
    csv_file: str
    workflow_file: str
    default_enabled: bool = True

    def folder_path(self, root: Path) -> Path:
        return root / self.folder


AUTOMATION_JOBS: list[AutomationJob] = [
    AutomationJob(
        job_id="ssp_sp",
        name="SSP-SP | Segurança Pública",
        folder="automations/ssp_sp",
        script="exec_diario_ssp.py",
        requirements="requirements.txt",
        csv_file="regras_ssp.csv",
        workflow_file="ssp_sp.yml",
        default_enabled=False,
    ),
    AutomationJob(
        job_id="prefeitura_diario_teste",
        name="Prefeitura SP Teste",
        folder="automations/prefeitura_teste",
        script="exec_diario_pref_teste.py",
        requirements="requirements.txt",
        csv_file="regras_prefeitura_teste.csv",
        workflow_file="prefeitura_diario_teste.yml",
        default_enabled=False,
    ),
    AutomationJob(
        job_id="governo_federal",
        name="Governo Federal",
        folder="automations/diario_uniao",
        script="exec_diario_uniao.py",
        requirements="requirements.txt",
        csv_file="regras_diario_uniao.csv",
        workflow_file="governo_federal.yml",
    ),
    AutomationJob(
        job_id="governo_sp",
        name="Governo SP",
        folder="automations/governo_sp",
        script="exec_diario_govsp.py",
        requirements="requirements.txt",
        csv_file="regras_govsp.csv",
        workflow_file="governo_sp.yml",
    ),
    AutomationJob(
        job_id="automacao_rj",
        name="Diario Oficial RJ",
        folder="automations/governo_rj",
        script="exec_diario_govrj.py",
        requirements="requirements_rj.txt",
        csv_file="regras_govrj.csv",
        workflow_file="automacao_rj.yml",
    ),
    AutomationJob(
        job_id="pref_saquarema",
        name="Prefeitura Saquarema",
        folder="automations/saquarema",
        script="exec_diario_saquarema.py",
        requirements="requirements_saquarema.txt",
        csv_file="regras_saquarema.csv",
        workflow_file="pref_saquarema.yml",
    ),
    AutomationJob(
        job_id="prefeitura_diario",
        name="Prefeitura SP",
        folder="automations/prefeitura",
        script="exec_diario_pref.py",
        requirements="requirements.txt",
        csv_file="regras_prefeitura.csv",
        workflow_file="prefeitura_diario.yml",
    ),
    AutomationJob(
        job_id="dou_seta",
        name="DOU SETA",
        folder="automations/dou_seta",
        script="exec_diario_douseta.py",
        requirements="requirements.txt",
        csv_file="regras_douseta.csv",
        workflow_file="dou-seta.yml",
    ),
]

JOBS_BY_ID = {job.job_id: job for job in AUTOMATION_JOBS}

# Na branch de integração estes dois perfis entram pelo fluxo com revisão humana.
# O dashboard e o scheduler anteriores continuam atendendo os seis perfis já operados.
LEGACY_JOBS = [job for job in AUTOMATION_JOBS if job.job_id not in {"ssp_sp", "prefeitura_diario_teste"}]
LEGACY_JOBS_BY_ID = {job.job_id: job for job in LEGACY_JOBS}
