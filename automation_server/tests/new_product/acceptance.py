"""Executar somente no compose de testes. Exercita HTTP, broker, banco, índice e captura SMTP."""

import argparse
import atexit
import base64
import hmac
import secrets
import time
import uuid
from pathlib import Path

import requests

from prompta.db import transaction
from prompta.identity import new_otp, password_hash
from prompta.policies import PILOT, SOURCES


def wait(check, timeout=120):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = check()
        if result:
            return result
        time.sleep(1)
    raise AssertionError("Tempo limite aguardando " + check.__name__)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--live",
        action="store_true",
        help="Executar coleta real e encerrar antes da decisão humana",
    )
    parser.add_argument(
        "--retry-batch", help="Lote real anterior para reprocessar perfis selecionados"
    )
    parser.add_argument("--journals", nargs="+", choices=list(SOURCES))
    parser.add_argument(
        "--restart-drill",
        action="store_true",
        help="Aguardar a parada e a retomada do broker e dos workers de fixture",
    )
    args = parser.parse_args()
    if args.restart_drill and args.live:
        parser.error("O ensaio de interrupção usa somente a fixture")

    def barrier(stage):
        if args.restart_drill:
            marker = Path("/tmp") / ("prompta-drill-" + stage)
            marker.with_suffix(".ready").touch()
            print("Barreira de ensaio:", stage, flush=True)
            wait(marker.with_suffix(".continue").exists, timeout=300)

    key = uuid.uuid4().hex
    email = f"qa-{key}@example.invalid"
    secret = new_otp()
    password = secrets.token_urlsafe(30)

    def retire_test_account():
        with transaction() as c:
            c.execute("UPDATE users SET active=false WHERE email=%s", (email,))
            c.execute(
                "DELETE FROM sessions USING users WHERE sessions.account=users.id AND users.email=%s",
                (email,),
            )

    with transaction() as c:
        c.execute(
            """INSERT INTO users(email,name,password,role,scopes,otp)
            VALUES(%s,'Integração automatizada',%s,'admin',%s,%s)""",
            (email, password_hash(password), list(SOURCES), secret),
        )
    atexit.register(retire_test_account)
    counter = int(time.time()) // 30
    mac = hmac.digest(base64.b32decode(secret), counter.to_bytes(8, "big"), "sha1")
    start = mac[-1] & 15
    code = f"{(int.from_bytes(mac[start:start+4],'big')&0x7fffffff)%1000000:06d}"
    base = "http://api:8000/api/v1"
    client = requests.Session()
    reply = client.post(
        base + "/session",
        json={"email": email, "password": password, "code": code},
        timeout=15,
    )
    reply.raise_for_status()
    # O proxy local do ensaio usa HTTP na rede privada. O cookie de produção é Secure.
    client.headers.update(
        {
            "X-CSRF-Token": reply.json()["csrf"],
            "Cookie": "prompta=" + reply.cookies["prompta"],
        }
    )

    def call(method, path, expected=200, **kwargs):
        r = client.request(method, base + path, timeout=20, **kwargs)
        assert r.status_code == expected, (method, path, r.status_code, r.text[:300])
        return r.json()

    headers = {"Idempotency-Key": key}
    body = {
        "journal_ids": list(SOURCES),
        "mode": "homologacao",
        "edition_date": "2026-11-27",
    }
    if args.retry_batch:
        if not args.live or not args.journals:
            parser.error("Informe --live e --journals para reprocessar")
        previous = call("GET", "/run-batches/" + args.retry_batch)["runs"]
        for parent in previous:
            if parent["journal"] in args.journals and parent["status"] in (
                "FALHA_TECNICA",
                "BLOQUEADO_QUALIDADE",
                "EM_REVISAO",
            ):
                result = call(
                    "POST",
                    "/runs/" + parent["id"] + "/reprocess",
                    202,
                    headers={"Idempotency-Key": key + parent["id"]},
                )
                print(parent["journal"], "novo lote", result["id"], flush=True)
        call("DELETE", "/session")
        return
    batch = call("POST", "/run-batches", 202, headers=headers, json=body)
    assert batch == call("POST", "/run-batches", 202, headers=headers, json=body)
    assert len(batch["runs"]) == 8
    ids = {r["id"] for r in batch["runs"]}
    if args.live:
        print("Lote da rodada real:", batch["id"], flush=True)

        def terminal():
            states = call("GET", "/run-batches/" + batch["id"])["runs"]
            finished = {
                "EM_REVISAO",
                "SEM_EDICAO",
                "SEM_PAUTA",
                "FALHA_TECNICA",
                "BLOQUEADO_QUALIDADE",
            }
            return states if all(r["status"] in finished for r in states) else None

        for record in wait(terminal, timeout=2400):
            print(
                record["journal"],
                record["edition"],
                record["actual"],
                record["status"],
                record["failure"],
                flush=True,
            )
        call("DELETE", "/session")
        with transaction() as c:
            c.execute("UPDATE users SET active=false WHERE email=%s", (email,))
        return

    def reviews():
        data = [r for r in call("GET", "/reviews") if r["id"] in ids]
        if len(data) == 8:
            return data
        states = call("GET", "/run-batches/" + batch["id"])["runs"]
        assert not any(
            s["status"] in ("FALHA_TECNICA", "BLOQUEADO_QUALIDADE") for s in states
        ), states
        return None

    pending = wait(reviews)
    for entry in pending:
        detail = call("GET", "/runs/" + entry["id"])
        files = detail["manifest"]["files"]
        assert files and all(
            f["url"] == "https://example.invalid/edicao/2026-11-27" for f in files
        ), "Aprovação automatizada restrita à fixture"
    capture = "http://capture:8025/api/v1/messages"

    def captured():
        r = requests.get(capture, params={"limit": 200}, timeout=10)
        r.raise_for_status()
        return [
            m for m in r.json()["messages"] if any(i in m["MessageID"] for i in ids)
        ]

    assert not captured()
    barrier("review")
    for r in pending:
        path = f"/reports/{r['id']}/versions/{r['version']}"
        preview = call("GET", path + "/preview")
        assert preview["artifact"]["to"] == [PILOT]
        reject = r["journal"] == "prefeitura_diario_teste"
        decision = {
            "decision": "rejeitar" if reject else "aprovar",
            "reason": "Amostra" if reject else "",
            "expected_hash": preview["hash"],
        }
        call(
            "POST",
            path + "/decisions",
            409,
            json={**decision, "expected_hash": "0" * 64},
        )
        call("POST", path + "/decisions", json=decision)
        call("POST", path + "/decisions", json=decision)
    if args.restart_drill:
        assert not captured()
    barrier("decisions")
    wait(lambda: len(captured()) == 7)
    for m in captured():
        assert (
            [a["Address"] for a in m["To"]] == [PILOT] and not m["Cc"] and not m["Bcc"]
        )

    def indexed():
        with transaction() as c:
            return (
                c.execute(
                    """SELECT count(*) AS n FROM outbox WHERE run=ANY(%s::uuid[])
                AND topic='index' AND status='CONCLUIDO'""",
                    (list(ids),),
                ).fetchone()["n"]
                == 7
            )

    wait(indexed)
    history = call("GET", "/history/search?mode=homologacao&journal=ssp_sp")
    assert any(r["id"] in ids and r["items"][0]["evidence"] for r in history)
    conversation = call("POST", "/conversations", 201)["id"]
    answer = call(
        "POST",
        f"/conversations/{conversation}/messages",
        json={
            "question": "Polícia Civil",
            "journal": "ssp_sp",
            "include_homologacao": True,
        },
    )
    assert answer["citations"] and all(
        item["journal"] == "ssp_sp" for item in answer["citations"]
    )
    rejected = next(r for r in pending if r["journal"] == "prefeitura_diario_teste")
    original = f"/reports/{rejected['id']}/versions/1"
    call("POST", original + "/revise", 202)

    def revised():
        return next(
            (
                r
                for r in call("GET", "/reviews")
                if r["id"] == rejected["id"] and r["version"] == 2
            ),
            None,
        )

    revised_report = wait(revised)
    assert call("GET", original + "/preview")["decision"] == "rejeitar"
    assert revised_report["hash"] != rejected["hash"]
    assert len(captured()) == 7
    new_path = f"/reports/{rejected['id']}/versions/2"
    corrected = call("GET", new_path + "/preview")
    assert corrected["artifact"]["to"] == [PILOT]
    assert not corrected["artifact"]["cc"] and not corrected["artifact"]["bcc"]
    call(
        "POST",
        new_path + "/decisions",
        json={"decision": "aprovar", "expected_hash": corrected["hash"], "reason": ""},
    )
    wait(lambda: len(captured()) == 8)
    corrected_messages = [m for m in captured() if rejected["id"] in m["MessageID"]]
    assert len(corrected_messages) == 1 and ".2@" in corrected_messages[0]["MessageID"]
    assert [a["Address"] for a in corrected_messages[0]["To"]] == [PILOT]
    assert not corrected_messages[0]["Cc"] and not corrected_messages[0]["Bcc"]
    # A revogação de escopo vale no próximo turno, inclusive com uma conversa já aberta.
    with transaction() as c:
        c.execute(
            "UPDATE users SET scopes=ARRAY['governo_sp'] WHERE email=%s", (email,)
        )
    call(
        "POST",
        f"/conversations/{conversation}/messages",
        404,
        json={
            "question": "Polícia Civil",
            "journal": "ssp_sp",
            "include_homologacao": True,
        },
    )
    call("GET", "/runs/" + rejected["id"], 404)
    print(
        "8 perfis em revisão; 7 aprovações iniciais e 1 rejeição; v2 aprovada separadamente; 8 capturas locais."
    )
    print("Lote de fixture:", batch["id"])
    call("DELETE", "/session")


if __name__ == "__main__":
    main()
