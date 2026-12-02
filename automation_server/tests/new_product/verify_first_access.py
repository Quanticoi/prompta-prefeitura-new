"""Primeiro administrador e entrada em duas etapas em um banco descartável."""

import base64
import contextlib
import hmac
import io
import json
import os
import secrets
import sys
import time
from unittest.mock import patch
from uuid import uuid4

import psycopg
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.conninfo import make_conninfo
from prompta.__main__ import main as cli
from prompta.api import app
from prompta.db import migrate, transaction
from prompta.identity import password_hash


def code(key):
    mac = hmac.digest(
        base64.b32decode(key), (int(time.time()) // 30).to_bytes(8, "big"), "sha1"
    )
    offset = mac[-1] & 15
    return f"{(int.from_bytes(mac[offset:offset+4],'big')&0x7fffffff)%1000000:06d}"


def verify():
    migrate()
    client = TestClient(app, base_url="https://testserver")
    email = "primeiro@example.invalid"
    password = secrets.token_urlsafe(20)

    def invite():
        output = io.StringIO()
        with (
            contextlib.redirect_stdout(output),
            patch.object(sys, "argv", ["prompta", "first-access", "--email", email]),
        ):
            cli()
        return output.getvalue().strip()

    def post(path, data):
        return client.post("/api/v1/" + path, json=data)

    previous, token = invite(), invite()
    assert post("first-access", {"token": previous}).status_code == 410
    config = {
        "PRODUCT_ROOT_EMAIL": email,
        "PRODUCT_PUBLIC_URL": "https://painel.example.invalid",
        "PRODUCT_ROOT_SECRET_ARN": "arn:aws:secretsmanager:sa-east-1:123456789012:secret:prompta/root-AbCdEf",
    }

    def pipeline():
        output = io.StringIO()
        with (
            contextlib.redirect_stdout(output),
            patch.dict(os.environ, config),
            patch.object(sys, "argv", ["prompta", "bootstrap-root"]),
        ):
            cli()
        return output.getvalue()

    with patch("prompta.root_access.boto3.client") as aws:
        publish = aws.return_value.put_secret_value
        publish.side_effect = RuntimeError("Falha simulada")
        try:
            pipeline()
        except RuntimeError:
            pass
        else:
            raise AssertionError("Falha de publicação deve falhar o job")
        assert post("first-access", {"token": token}).status_code == 200
        publish.side_effect = None
        output = pipeline()
        url = json.loads(publish.call_args.kwargs["SecretString"])["activation_url"]
        assert url.startswith(config["PRODUCT_PUBLIC_URL"] + "/primeiro-acesso#")
        assert post("first-access", {"token": token}).status_code == 410
        token = url.split("#")[1]
        assert token not in output and token not in pipeline()
        assert publish.call_count == 2
        with transaction() as c:
            c.execute("UPDATE first_access SET expires=now()")
        pipeline()
        assert publish.call_count == 3
        assert post("first-access", {"token": token}).status_code == 410
        token = json.loads(publish.call_args.kwargs["SecretString"])[
            "activation_url"
        ].split("#")[1]
    credentials = {"email": email, "password": password}
    challenge = post("first-access", {"token": token}).json()
    assert challenge["email"] == email
    setup = {
        "token": token,
        "password": password,
        "name": "Ensaio",
        "code": code(challenge["key"]),
    }
    assert (
        post(
            "first-access/complete",
            {**setup, "code": str((int(setup["code"]) + 12345) % 1000000).zfill(6)},
        ).status_code
        == 422
    )
    assert post("first-access/complete", setup).status_code == 200
    assert client.get("/api/v1/me").json()["role"] == "root"
    with patch("prompta.root_access.boto3.client") as aws:
        assert "já está cadastrado" in pipeline()
        aws.assert_not_called()
    csrf = client.get("/api/v1/me").json()["csrf"]
    headers = {"X-CSRF-Token": csrf}
    assert (
        client.post(
            "/api/v1/roles",
            headers=headers,
            json={
                "name": "revisor",
                "permissions": ["review.decide"],
            },
        ).status_code
        == 201
    )
    for role in ("admin", "revisor"):
        assert (
            client.post(
                "/api/v1/users",
                headers=headers,
                json={
                    "name": role,
                    "email": role + "@example.invalid",
                    "role": role,
                    "scopes": ["ssp_sp"],
                    "password": secrets.token_urlsafe(20),
                },
            ).status_code
            == 201
        )
    assert post("first-access/complete", setup).status_code == 410
    client.cookies.clear()
    assert post("session", {**credentials, "password": "incorreta"}).status_code == 401
    assert post("session", credentials).status_code == 202
    assert client.get("/api/v1/me").status_code == 401
    assert post("session", {**credentials, "code": setup["code"]}).status_code == 401
    with transaction() as c:
        c.execute(
            "INSERT INTO users(email,name,password,role,scopes) VALUES('leitor@example.invalid','Leitor',%s,'leitor','{}')",
            (password_hash(password),),
        )
    assert (
        post(
            "session", {"email": "leitor@example.invalid", "password": password}
        ).status_code
        == 200
    )
    assert client.get("/api/v1/me").json()["role"] == "leitor"


def main():
    url = os.environ["PRODUCT_DATABASE_URL"]
    name = "prompta_access_" + uuid4().hex
    with psycopg.connect(url, autocommit=True) as c:
        c.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        try:
            with patch.dict(
                os.environ, PRODUCT_DATABASE_URL=make_conninfo(url, dbname=name)
            ):
                verify()
        finally:
            c.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(name)))
    print(
        "Ativação de uso único, acesso administrativo e entrada do leitor verificados."
    )


if __name__ == "__main__":
    main()
