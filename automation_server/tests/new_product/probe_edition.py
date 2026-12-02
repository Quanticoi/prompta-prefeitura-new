"""Matriz de evidência da coleta real sem aprovação, envio ou chamada a modelo."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date
import json
from prompta.policies import inventory, select
from prompta.sources import MissingEdition, collect
from prompta.worker import save_object


def probe(profile):
    job, rules, _ = profile
    edition = date(2026, 11, 27)
    result = {"journal": job.job_id, "requested": str(edition)}
    try:
        manifest, acts = collect(job.job_id, edition, save_object)
        selected = sum(
            select(
                job.job_id, rules, " ".join(a[k] for k in ("title", "text", "unit"))
            )["selected"]
            for a in acts
        )
        result.update(
            status="COLETADO",
            actual=manifest["actual"],
            files=len(manifest["files"]),
            publications=len(acts),
            candidates=selected,
        )
    except MissingEdition:
        result.update(status="SEM_EDICAO")
    except Exception as exc:
        result.update(status="FALHA_TECNICA", error=type(exc).__name__)
        if getattr(exc, "response", None) is not None:
            result["http_status"] = exc.response.status_code
    print(json.dumps(result, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(probe, inventory()))
