import argparse
import getpass
import json

from .db import event, migrate, transaction
from .identity import Account, new_otp, password_hash
from .policies import inventory
from .root_access import issue_first_access, pipeline_root


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "command",
        choices=(
            "inventory",
            "migrate",
            "import-legacy",
            "reindex",
            "bootstrap",
            "first-access",
            "bootstrap-root",
        ),
    )
    parser.add_argument("--email")
    args = parser.parse_args()
    if args.command == "inventory":
        print(
            json.dumps(
                {job.job_id: manifest for job, _, manifest in inventory()},
                ensure_ascii=False,
                indent=2,
            )
        )
    elif args.command == "reindex":
        with transaction() as c:
            rows = c.execute("""INSERT INTO outbox(run,version,topic)
                SELECT run,version,'index' FROM current_reports
                ON CONFLICT(run,version,topic) DO UPDATE SET status='PENDENTE',attempts=0,next_at=now()
                WHERE outbox.status!='PENDENTE' RETURNING id""").fetchall()
            event(c, "index.rebuild", jobs=len(rows))
        print(f"{len(rows)} trabalho(s) de indexação solicitado(s).")
    elif args.command == "import-legacy":
        from .migration import import_legacy

        print(json.dumps(import_legacy(), ensure_ascii=False, indent=2))
    elif args.command == "migrate":
        migrate()
        pipeline_root(optional=True)
    elif args.command == "bootstrap-root":
        pipeline_root()
    elif args.command == "first-access":
        print(issue_first_access(args.email or ""))
    else:
        account = Account(
            email=input("E-mail do root: ").strip(),
            name=input("Nome: ").strip(),
            password=getpass.getpass("Senha: "),
            role="root",
            scopes=[],
        )
        with transaction() as c:
            c.execute("SELECT pg_advisory_xact_lock(7342342)")
            if c.execute("SELECT id FROM users WHERE role='root'").fetchone():
                raise SystemExit("Bootstrap já utilizado")
            secret = new_otp()
            row = c.execute(
                """INSERT INTO users(email,name,password,role,scopes,otp) VALUES(%s,%s,%s,'root','{}',%s)
                          RETURNING id""",
                (account.email, account.name, password_hash(account.password), secret),
            ).fetchone()
            event(c, "root.bootstrap", row["id"])
        print("Cadastre a chave TOTP no autenticador:", secret)


if __name__ == "__main__":
    main()
