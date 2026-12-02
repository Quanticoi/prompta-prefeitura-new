import json
import os
import re
import secrets

import boto3
from botocore.config import Config

from .db import event, transaction
from .identity import new_otp, token_hash
from .policies import valid_mailbox


def issue_first_access(email, *, origin=None, secret_arn=None):
    email = email.strip().lower()
    if not valid_mailbox(email):
        raise SystemExit("Informe o e-mail individual do primeiro root.")
    destination = None
    if secret_arn is not None:
        arn = re.fullmatch(
            r"arn:aws(?:-[a-z-]+)?:secretsmanager:([a-z0-9-]+):[0-9]{12}:secret:[\w/+=.@-]+",
            secret_arn,
        )
        if not arn:
            raise SystemExit(
                "PRODUCT_ROOT_SECRET_ARN deve conter o ARN completo do segredo de ativação."
            )
        if not origin or not re.fullmatch(
            r"https://[a-zA-Z0-9.-]+(?::[0-9]{1,5})?/?", origin
        ):
            raise SystemExit("PRODUCT_PUBLIC_URL deve conter a origem HTTPS do painel.")
        origin = origin.rstrip("/")
        destination = f"{secret_arn} {origin}"

    with transaction() as c:
        c.execute("SELECT pg_advisory_xact_lock(7342342)")
        if c.execute("SELECT 1 FROM users WHERE role='root'").fetchone():
            if destination:
                return "O root já está cadastrado. Acesse o painel em /login."
            raise SystemExit("O root já está cadastrado. Acesse o painel em /login.")
        if c.execute("SELECT 1 FROM users WHERE email=%s", (email,)).fetchone():
            raise SystemExit("Esse e-mail já pertence a outra conta.")
        if (
            destination
            and c.execute(
                """SELECT 1 FROM first_access WHERE email=%s AND destination=%s
            AND expires>now() AND attempts<6""",
                (email, destination),
            ).fetchone()
        ):
            return "O link de ativação vigente está no Secrets Manager."
        token = secrets.token_urlsafe(40)
        c.execute(
            """INSERT INTO first_access(singleton,token,email,otp,expires,destination)
            VALUES(true,%s,%s,%s,now()+interval '20 minutes',%s)
            ON CONFLICT(singleton) DO UPDATE SET token=excluded.token,email=excluded.email,
            otp=excluded.otp,expires=excluded.expires,attempts=0,destination=excluded.destination""",
            (token_hash(token), email, new_otp(), destination),
        )
        if destination:
            client = boto3.client(
                "secretsmanager",
                region_name=arn.group(1),
                config=Config(
                    connect_timeout=5,
                    read_timeout=10,
                    retries={"total_max_attempts": 3},
                ),
            )
            client.put_secret_value(
                SecretId=secret_arn,
                SecretString=json.dumps(
                    {"activation_url": f"{origin}/primeiro-acesso#{token}"}
                ),
            )
        event(
            c,
            "root.activation.issued",
            channel="secretsmanager" if destination else "console",
        )
    return "Link de ativação publicado no Secrets Manager." if destination else token


def pipeline_root(*, optional=False):
    names = ("PRODUCT_ROOT_EMAIL", "PRODUCT_PUBLIC_URL", "PRODUCT_ROOT_SECRET_ARN")
    email, origin, arn = values = [os.getenv(name, "").strip() for name in names]
    if optional and not any(values):
        return
    if not all(values):
        raise SystemExit("Configure no job de migração: " + ", ".join(names))
    print(issue_first_access(email, origin=origin, secret_arn=arn))
