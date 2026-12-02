"""Aplicação original autenticada; startup local sem disparos agendados."""
import app as original_app
from pathlib import Path
from core import db
from .assets import configure_assets

app = original_app.app
configure_assets(app, original_app.templates, Path(original_app.__file__).parent / 'static' / 'style.css')
# A base main inicia o agendador incondicionalmente no startup original.
# Mantemos os middlewares, rotas, permissões e templates originais integralmente.
app.router.on_startup.remove(original_app.startup)


@app.on_event('startup')
def registrar_estado_local():
    db.init_db()
    db.recover_abandoned_runs()
    with db.get_connection() as conn:
        conn.execute("""
            INSERT INTO scheduler_jobs (job_id, workflow_file, is_enabled, retry_enabled)
            VALUES ('ssp_sp', 'ssp_sp.yml', FALSE, FALSE)
            ON CONFLICT (job_id) DO UPDATE SET is_enabled=FALSE, retry_enabled=FALSE, next_run_at=NULL
        """)
        conn.commit()
