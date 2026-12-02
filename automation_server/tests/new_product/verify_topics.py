"""Contratos de temas e distribuição. Banco descartável e transporte SMTP em memória."""

import os
from datetime import datetime, timezone
from uuid import uuid4
from unittest.mock import patch
import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo
from fastapi.testclient import TestClient
from prompta import api, worker
from prompta import catalog
from prompta.db import migrate, transaction, PERMISSIONS
from prompta.identity import principal
from prompta.policies import effective_recipients, PILOT
from prompta.topics import match_topics
from prompta.editorial import build_report, QualityBlock
from prompta.settings_api import cleanup, tick
from fixture_worker import simulated


def exercise():
    migrate()
    with transaction() as c:
        root = c.execute(
            """INSERT INTO users(email,name,password,role,scopes) VALUES('root@example.invalid','Root','x','root','{}') RETURNING *"""
        ).fetchone()
        root["permissions"] = list(PERMISSIONS)
    actor = root
    api.app.dependency_overrides[principal] = lambda: actor
    client = TestClient(api.app)

    def call(method, path, status=200, **kwargs):
        res = client.request(method, "/api/v1" + path, **kwargs)
        assert res.status_code == status, (
            method,
            path,
            res.status_code,
            res.text[:250],
        )
        return res.json()

    def account(name, scopes, role="leitor", active=True):
        record = call(
            "POST",
            "/users",
            201,
            json={
                "name": name,
                "email": name + "@example.invalid",
                "scopes": scopes,
                "role": role,
                "active": active,
                "password": "senha-apenas-teste-123",
            },
        )
        with transaction() as c:
            return c.execute(
                "SELECT u.*,r.permissions FROM users u JOIN roles r ON u.role=r.name WHERE u.id=%s",
                (record["id"],),
            ).fetchone()

    reader = account("leitor", ["ssp_sp"])
    other = account("outro", ["governo_sp"])
    account("bloqueado", ["ssp_sp"], active=False)
    call("POST", "/roles", 201, json={"name": "operador", "permissions": ["runs.read"]})
    account("operador", ["ssp_sp"], "operador")
    admin = account("editor", ["ssp_sp"], "admin")
    path = "/journals/ssp_sp/topics"
    rule = {
        "name": "Programa Parque Central",
        "aliases": ["Projeto Bosque Novo"],
        "context": [],
        "exceptions": ["estudo histórico"],
        "category": "todas",
    }

    def change(t, state, revision, config=rule):
        return call(
            "POST",
            path + "/" + str(t) + "/revisions",
            headers={"If-Match": str(revision)},
            json={
                "state": state,
                "rule": config,
                "starts": datetime.now(timezone.utc).isoformat(),
                "reason": "Orientação interna de ensaio",
            },
        )

    actor = reader
    call(
        "POST",
        path,
        422,
        json={
            "instruction": "Suspender esse assunto",
            "rule": {**rule, "name": "esse assunto"},
        },
    )
    proposal = call(
        "POST",
        path,
        201,
        json={"instruction": "Suspender a pauta até segunda ordem", "rule": rule},
    )
    topic = proposal["id"]
    actor = other
    call("GET", path, 404)
    call("GET", path + "/" + topic + "/revisions", 404)
    actor = admin
    change(topic, "ATIVO", 1)
    with transaction() as c:
        assert effective_recipients(c, "ssp_sp", "homologacao") == [PILOT]
        assert set(effective_recipients(c, "ssp_sp", "producao")) == {
            root["email"],
            reader["email"],
            admin["email"],
        }
    t = {"id": topic, "revision": 2, "config": {**rule, "category": "propositiva"}}
    assert (
        match_topics(
            {
                "text": "O novo projeto prevê a ampliação do bosque.",
                "category": "propositiva",
            },
            [t],
        )["code"]
        == "TOPIC_REVIEW_REQUIRED"
    )
    assert (
        match_topics({"text": "Projeto Bosque Novo", "category": "crise"}, [t]) is None
    )
    assert (
        match_topics({"text": "Projeto Bosque Novo", "category": "propositiva"}, [t])[
            "code"
        ]
        == "TOPIC_EMBARGO_MATCH"
    )
    assert (
        match_topics(
            {
                "text": "Projeto Bosque Novo; Pavimentação da rodovia",
                "category": "propositiva",
            },
            [t],
        )["code"]
        == "TOPIC_REVIEW_REQUIRED"
    )
    assert (
        match_topics(
            {"text": "escola", "category": "propositiva"},
            [{**t, "config": {**rule, "aliases": ["escola"]}}],
        )["code"]
        == "TOPIC_REVIEW_REQUIRED"
    )
    baseact = dict(
        unit="Prefeitura",
        artifact="a" * 64,
        reference="página",
        url="https://example.invalid/edicao",
        page=1,
        category="propositiva",
    )
    acts = [
        dict(
            baseact, id="1", title="Novo nome do programa", text="Projeto Bosque Novo"
        ),
        dict(
            baseact,
            id="2",
            title="Obra independente",
            text="Rodovia federal em construção",
        ),
    ]

    def prepare(data, mode="producao", parent=None):
        if parent:
            batch = call(
                "POST",
                "/runs/" + parent + "/reprocess",
                202,
                headers={"Idempotency-Key": uuid4().hex},
            )
        else:
            batch = call(
                "POST",
                "/run-batches",
                202,
                json={
                    "journal_ids": ["ssp_sp"],
                    "edition_date": "2026-11-27",
                    "mode": mode,
                },
                headers={"Idempotency-Key": uuid4().hex},
            )
        run = batch["runs"][0]["id"]
        with transaction() as c:
            row = c.execute(
                """SELECT r.*,j.name,p.config FROM runs r JOIN journals j ON j.id=r.journal JOIN policies p ON p.journal=r.journal AND p.version=r.version WHERE r.id=%s""",
                (run,),
            ).fetchone()
            row["manifest"] = {"files": [{"sha256": "a" * 64}]}
            row["candidates"] = data
            job = c.execute(
                "SELECT id FROM outbox WHERE run=%s LIMIT 1", (run,)
            ).fetchone()["id"]
            row.update(_version=1, _job=job, _attempt=1)
            c.execute(
                "UPDATE runs SET actual=edition,manifest=%s,candidates=%s WHERE id=%s",
                (
                    psycopg.types.json.Jsonb(row["manifest"]),
                    psycopg.types.json.Jsonb(data),
                    run,
                ),
            )
            with patch.object(
                worker,
                "build_report",
                lambda r, items: build_report(r, items, simulated),
            ):
                worker.editorial(c, row, 1)
        return run

    def preview(run):
        return call("GET", f"/reports/{run}/versions/1/preview")

    def approve(run):
        call(
            "POST",
            f"/reports/{run}/versions/1/decisions",
            json={"decision": "aprovar", "expected_hash": preview(run)["hash"]},
        )

    def dispatch(run, smtp):
        with transaction() as c:
            row = c.execute("SELECT * FROM runs WHERE id=%s", (run,)).fetchone()
            job = c.execute(
                "SELECT * FROM outbox WHERE run=%s AND topic='delivery'", (run,)
            ).fetchone()
            with patch.object(worker, "ReceiptSMTP", smtp):
                return worker.deliver(c, row, job)

    from unittest.mock import MagicMock

    smtp = MagicMock()
    fake = smtp.return_value.__enter__.return_value
    fake.send_message.return_value = {}
    fake.receipt = "250 fixture"
    first = prepare(acts)
    assert [i["title"] for i in preview(first)["artifact"]["items"]] == [
        "Obra independente"
    ]
    assert "Orientação interna" not in str(preview(first)["artifact"])
    approved_to = preview(first)["artifact"]["to"]
    assert set(approved_to) == {root["email"], reader["email"], admin["email"]}
    approve(first)
    assert dispatch(first, smtp) == "ACEITO_SMTP"
    assert fake.send_message.call_args.kwargs["to_addrs"] == approved_to
    # Nenhuma conexão real é aberta, inclusive para endereços de fixture.
    skip = prepare(acts[:1])
    steps = call("GET", f"/runs/{skip}/agent-steps")
    assert steps["status"] == "SEM_PAUTA" and not steps["calls"]
    assert any(s["code"] == "SEM_CANDIDATOS" for s in steps["steps"])
    change(topic, "LIBERADO", 2)
    regenerated = prepare(acts, parent=first)
    assert len(preview(regenerated)["artifact"]["items"]) == 2
    approve(regenerated)
    # Proposta a partir de um boletim com origem validada pelo servidor.
    proposal = call(
        "POST",
        path,
        201,
        json={
            "rule": rule,
            "instruction": "Suspender novamente",
            "source_run": regenerated,
            "source_version": 1,
            "source_item": 0,
        },
    )
    assert change(proposal["id"], "ATIVO", 1)["affected"] >= 1
    with transaction() as c:
        assert (
            c.execute(
                "SELECT status FROM outbox WHERE topic='delivery' AND run=%s",
                (regenerated,),
            ).fetchone()["status"]
            == "BLOQUEADO_EDITORIAL"
        )
    smtp.reset_mock()
    try:
        dispatch(regenerated, smtp)
    except (ValueError, QualityBlock):
        pass
    else:
        raise AssertionError("Suspensão posterior à aprovação ignorada")
    smtp.assert_not_called()
    eligible = prepare(acts)
    approve(eligible)
    with transaction() as c:
        c.execute("UPDATE users SET active=false WHERE id=%s", (reader["id"],))
    try:
        dispatch(eligible, smtp)
    except ValueError:
        pass
    else:
        raise AssertionError("Destinatário revogado aceito")
    smtp.assert_not_called()
    revisions = call("GET", path + "/" + topic + "/revisions")
    assert first in next(r for r in revisions if r["revision"] == 2)["affected_runs"]
    with transaction() as c:
        c.execute(
            "UPDATE reports SET decided=now()-interval '4 days' WHERE run=%s", (first,)
        )
        c.execute("UPDATE outbox SET status='CONCLUIDO' WHERE run=%s", (first,))
    cleanup()
    with transaction() as c:
        assert (
            c.execute("SELECT candidates FROM runs WHERE id=%s", (first,)).fetchone()[
                "candidates"
            ]
            is None
        )
    trace = call("GET", f"/runs/{first}/agent-steps")
    assert trace["steps"][0]["evidence"][0]["revision"] == 2
    assert "prompt" not in str(trace["steps"]).lower()
    actor = other
    call("GET", f"/runs/{first}/agent-steps", 404)
    actor = root
    path = "/journals/ssp_sp/schedules"
    imported = call("GET", "/journals/governo_sp/schedules/workflow")
    assert imported["timezone"] == "UTC" and imported["cron"]
    previous = call("GET", path)
    plan = {"enabled": False, "timezone": "America/Sao_Paulo", "cron": ["* * * * *"]}
    paused = call(
        "PUT", path, headers={"If-Match": str(previous.get("revision", 0))}, json=plan
    )
    tick()
    assert call("GET", path)["applied_revision"] == paused["revision"]
    with transaction() as c:
        assert not c.execute(
            "SELECT 1 FROM runs WHERE trigger_type='agenda'"
        ).fetchone()
    call(
        "PUT",
        path,
        409,
        headers={"If-Match": str(previous.get("revision", 0))},
        json=plan,
    )
    active = call(
        "PUT",
        path,
        headers={"If-Match": str(paused["revision"])},
        json={**plan, "enabled": True},
    )
    tick()
    assert call("GET", path)["applied_revision"] == active["revision"]
    with transaction() as c:
        scheduled = c.execute(
            "SELECT id,edition FROM runs WHERE trigger_type='agenda'"
        ).fetchone()
    run_id = scheduled["id"]

    def collect_fixture(journal, edition, archive):
        trail = call("GET", f"/runs/{run_id}/agent-steps")
        assert any(
            s["step"] == "extracao" and s["ended"] is None for s in trail["steps"]
        )
        return {"files": [{"sha256": "a" * 64}], "actual": edition.isoformat()}, [
            {**acts[1], "text": "Polícia Civil. " * 240}
        ]

    with patch.object(worker, "collect", collect_fixture):
        for queue in ("source", "editorial"):
            with transaction() as c:
                job = c.execute(
                    "SELECT id FROM outbox WHERE run=%s AND topic=%s", (run_id, queue)
                ).fetchone()["id"]
            worker.process.push_request(delivery_info={"routing_key": queue})
            try:
                worker.process.run(job)
            finally:
                worker.process.pop_request()
    history = call("GET", f"/runs/{run_id}/agent-steps")
    assert history["trigger_type"] == "agenda" and history["processing_seconds"] > 0
    assert history["status"] == "EM_REVISAO", history["failure"]
    assert all(s["ended"] for s in history["steps"])
    artifact = preview(str(run_id))["artifact"]
    refs = artifact["items"][0]["evidence"][0]["catalog_refs"]
    assert len(refs) == 2 and all(len(r["sha256"]) == len(r["id"]) == 64 for r in refs)
    with catalog.ExcerptCatalog() as backend:
        published = preview(first)["artifact"]["items"][0]["evidence"][0]
        recovered = backend.read_selected(
            [published], {published["id"]: published["catalog_refs"]}
        )
        assert recovered[0]["text"] == published["text"]
    print(
        "Proposta, acesso, suspensão, reprocessamento, trilha e distribuição por papel verificados. SMTP totalmente em memória."
    )


def main():
    original = os.environ["PRODUCT_DATABASE_URL"]
    dbname = "prompta_test_" + uuid4().hex
    with psycopg.connect(original, autocommit=True) as c:
        c.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(dbname)))
        try:
            with (
                patch.object(catalog, "INDEX", dbname),
                patch.dict(
                    os.environ,
                    PRODUCT_RUN_MODE="producao",
                    PRODUCT_DATABASE_URL=make_conninfo(original, dbname=dbname),
                    PRODUCT_SMTP_HOST="capture",
                    PRODUCT_SMTP_PORT="1025",
                ),
            ):
                exercise()
        finally:
            api.app.dependency_overrides.clear()
            c.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(dbname)))
            with catalog.ExcerptCatalog() as backend:
                response = backend.http.delete(f"{backend.url}/{dbname}", timeout=15)
                if response.status_code != 404:
                    response.raise_for_status()


if __name__ == "__main__":
    main()
