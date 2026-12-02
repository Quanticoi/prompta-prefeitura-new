import base64
import hashlib
import hmac
import secrets
import time
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import BaseModel, Field, field_validator

from .db import PERMISSIONS, event, transaction
from .policies import installation_mode, valid_mailbox

router = APIRouter()


def password_hash(password, salt=None):
    salt = salt or secrets.token_hex(16)
    key = hashlib.scrypt(password.encode(), salt=salt.encode(), n=16384, r=8, p=1)
    return salt + ":" + key.hex()


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def new_otp():
    return base64.b32encode(secrets.token_bytes(20)).decode()


def match_otp(secret, code):
    for step in range(int(time.time()) // 30 - 1, int(time.time()) // 30 + 2):
        mac = hmac.digest(base64.b32decode(secret), step.to_bytes(8, "big"), "sha1")
        offset = mac[-1] & 15
        number = (
            int.from_bytes(mac[offset : offset + 4], "big") & 0x7FFFFFFF
        ) % 1000000
        if hmac.compare_digest(f"{number:06d}", code):
            return step
    return None


class Input(BaseModel):
    model_config = {"extra": "forbid"}


class Login(Input):
    email: str = Field(max_length=320)
    password: str = Field(min_length=1, max_length=256)
    code: str = Field(default="", pattern=r"^([0-9]{6})?$")


def user_view(row):
    return {
        k: row[k]
        for k in (
            "id",
            "email",
            "name",
            "role",
            "scopes",
            "active",
            "revision",
            "last_login",
        )
    }


@router.post("/session")
def login(body: Login, response: Response):
    with transaction() as c:
        user = c.execute(
            "SELECT * FROM users WHERE email=%s FOR UPDATE",
            (body.email.strip().lower(),),
        ).fetchone()
        saved = user["password"] if user else "00000000000000000000000000000000:invalid"
        valid = hmac.compare_digest(
            password_hash(body.password, saved.split(":")[0]), saved
        )
        if (
            valid
            and user
            and user["active"]
            and user["role"] != "leitor"
            and user["otp"]
            and not body.code
        ):
            response.status_code = 202
            response.headers["Cache-Control"] = "no-store"
            return {"next": "authenticator"}
        step = match_otp(user["otp"], body.code) if user and user["otp"] else None
        accepted = (
            valid
            and user
            and user["active"]
            and (
                user["role"] == "leitor"
                or (step is not None and step > (user["otp_step"] or 0))
            )
        )
        event(
            c, "login.ok" if accepted else "login.denied", user["id"] if user else None
        )
        if accepted:
            c.execute(
                "UPDATE users SET last_login=now(),otp_step=%s WHERE id=%s",
                (step, user["id"]),
            )
            return open_session(c, user["id"], response)
    raise HTTPException(401, "Credenciais inválidas")


def open_session(c, account, response):
    token, csrf = secrets.token_urlsafe(40), secrets.token_urlsafe(32)
    c.execute(
        "INSERT INTO sessions VALUES(%s,%s,%s,now()+interval '8 hours')",
        (token_hash(token), account, csrf),
    )
    response.set_cookie(
        "prompta", token, httponly=True, secure=True, samesite="strict", max_age=28800
    )
    response.headers["Cache-Control"] = "no-store"
    return {"csrf": csrf}


class Enrollment(Input):
    token: str = Field(min_length=40, max_length=128)


class FinishEnrollment(Enrollment):
    name: str = Field(min_length=1, max_length=160)
    password: str = Field(min_length=12, max_length=256)
    code: str = Field(pattern=r"^[0-9]{6}$")


def pending_enrollment(c, body):
    invite = c.execute(
        """SELECT * FROM first_access WHERE token=%s AND expires>now() AND attempts<6
        AND NOT EXISTS(SELECT 1 FROM users WHERE role='root') FOR UPDATE""",
        (token_hash(body.token),),
    ).fetchone()
    if not invite:
        raise HTTPException(
            410,
            "Este link de ativação perdeu a validade.",
        )
    return invite


@router.post("/first-access")
def enroll(body: Enrollment, response: Response):
    with transaction() as c:
        invite = pending_enrollment(c, body)
        response.headers["Cache-Control"] = "no-store"
        return {"email": invite["email"], "key": invite["otp"]}


@router.post("/first-access/complete")
def complete_enrollment(body: FinishEnrollment, response: Response):
    with transaction() as c:
        c.execute("SELECT pg_advisory_xact_lock(7342342)")
        invite = pending_enrollment(c, body)
        step = match_otp(invite["otp"], body.code)
        if step is not None:
            account = c.execute(
                """INSERT INTO users(email,name,password,role,scopes,otp,otp_step,last_login)
              VALUES(%s,%s,%s,'root','{}',%s,%s,now()) RETURNING id""",
                (
                    invite["email"],
                    body.name.strip(),
                    password_hash(body.password),
                    invite["otp"],
                    step,
                ),
            ).fetchone()
            c.execute("DELETE FROM first_access")
            event(c, "root.bootstrap", account["id"])
            return open_session(c, account["id"], response)
        c.execute("UPDATE first_access SET attempts=attempts+1")
    raise HTTPException(422, "Confira o código atual no aplicativo autenticador.")


def principal(request: Request):
    token = token_hash(request.cookies.get("prompta", ""))
    with transaction() as c:
        row = c.execute(
            """SELECT u.*,s.csrf,r.permissions FROM sessions s JOIN users u ON u.id=s.account
                          JOIN roles r ON r.name=u.role WHERE s.token=%s AND s.expires>now() AND u.active""",
            (token,),
        ).fetchone()
    if not row:
        raise HTTPException(401, "Sessão expirada")
    if request.method not in ("GET", "HEAD", "OPTIONS") and not hmac.compare_digest(
        request.headers.get("X-CSRF-Token", ""), row["csrf"]
    ):
        raise HTTPException(403, "Token CSRF inválido")
    return row


def require(user, permission, journal=None):
    if journal and user["role"] != "root" and journal not in user["scopes"]:
        raise HTTPException(404, "Recurso indisponível")
    if permission not in user["permissions"]:
        raise HTTPException(403, "Permissão insuficiente")


@router.get("/me")
def me(user=Depends(principal)):
    return {
        **user_view(user),
        "permissions": user["permissions"],
        "csrf": user["csrf"],
        "run_mode": installation_mode(),
    }


@router.delete("/session")
def logout(request: Request, response: Response, user=Depends(principal)):
    with transaction() as c:
        c.execute(
            "DELETE FROM sessions WHERE token=%s",
            (token_hash(request.cookies["prompta"]),),
        )
        event(c, "logout", user["id"])
    response.delete_cookie("prompta", secure=True, httponly=True, samesite="strict")
    return {"ok": True}


class Account(Input):
    email: str = Field(
        min_length=3, max_length=320, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
    )
    name: str = Field(min_length=1, max_length=160)
    role: str
    scopes: list[str]
    active: bool = True
    password: str | None = Field(default=None, min_length=12, max_length=256)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value):
        if not valid_mailbox(value):
            raise ValueError("Informe um endereço de e-mail individual")
        return value.lower()


def authorize_account(c, user, role, scopes):
    require(user, "users.manage")
    assigned = c.execute("SELECT * FROM roles WHERE name=%s", (role,)).fetchone()
    if not assigned:
        raise HTTPException(422, "Papel inválido")
    ids = {r["id"] for r in c.execute("SELECT id FROM journals")}
    if set(scopes) - ids:
        raise HTTPException(422, "Diário inválido")
    if user["role"] != "root" and (
        role == "root"
        or set(scopes) - set(user["scopes"])
        or set(assigned["permissions"]) - set(user["permissions"])
    ):
        raise HTTPException(403, "Delegação fora do escopo")


@router.get("/users")
def users(user=Depends(principal)):
    require(user, "users.manage")
    with transaction() as c:
        return [
            user_view(r)
            for r in c.execute(
                """SELECT u.* FROM users u JOIN roles r ON r.name=u.role
            WHERE %s OR (role!='root' AND scopes <@ %s AND permissions <@ %s) ORDER BY email""",
                (user["role"] == "root", user["scopes"], user["permissions"]),
            )
        ]


@router.post("/users", status_code=201)
def add_account(body: Account, user=Depends(principal)):
    with transaction() as c:
        authorize_account(c, user, body.role, body.scopes)
        if not body.password:
            raise HTTPException(422, "Senha inicial obrigatória")
        otp = new_otp() if body.role != "leitor" else None
        row = c.execute(
            """INSERT INTO users(email,name,role,scopes,password,otp,active)
            VALUES(%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
            (
                body.email,
                body.name,
                body.role,
                body.scopes,
                password_hash(body.password),
                otp,
                body.active,
            ),
        ).fetchone()
        event(c, "users.create", user["id"], target=str(row["id"]))
        return {**user_view(row), "enrollment_secret": otp}


@router.patch("/users/{account}")
def change_account(
    account: UUID, body: Account, if_match: int = Header(gt=0), user=Depends(principal)
):
    with transaction() as c:
        c.execute("SELECT pg_advisory_xact_lock(7342342)")
        authorize_account(c, user, body.role, body.scopes)
        old = c.execute(
            "SELECT * FROM users WHERE id=%s FOR UPDATE", (account,)
        ).fetchone()
        if not old:
            raise HTTPException(404, "Usuário indisponível")
        authorize_account(c, user, old["role"], old["scopes"])
        if old["revision"] != if_match:
            raise HTTPException(409, "Usuário alterado")
        if (
            old["role"] == "root"
            and old["active"]
            and (body.role != "root" or not body.active)
        ):
            if not c.execute(
                "SELECT 1 FROM users WHERE active AND role='root' AND id!=%s",
                (account,),
            ).fetchone():
                raise HTTPException(409, "O último root ativo precisa ser preservado")
        otp = old["otp"] or (new_otp() if body.role != "leitor" else None)
        row = c.execute(
            """UPDATE users SET email=%s,name=%s,role=%s,scopes=%s,active=%s,password=%s,
            otp=%s,revision=revision+1 WHERE id=%s RETURNING *""",
            (
                body.email,
                body.name,
                body.role,
                body.scopes,
                body.active,
                password_hash(body.password) if body.password else old["password"],
                otp,
                account,
            ),
        ).fetchone()
        c.execute("DELETE FROM sessions WHERE account=%s", (account,))
        event(
            c, "users.update", user["id"], target=str(account), revision=row["revision"]
        )
        return {**user_view(row), "enrollment_secret": otp if not old["otp"] else None}


class Role(Input):
    name: str = Field(pattern=r"^[a-z][a-z0-9_.-]{1,63}$")
    permissions: list[str]


@router.get("/roles")
def roles(user=Depends(principal)):
    require(user, "users.manage")
    with transaction() as c:
        return c.execute(
            "SELECT * FROM roles WHERE permissions <@ %s ORDER BY name",
            (user["permissions"],),
        ).fetchall()


@router.post("/roles", status_code=201)
def add_role(body: Role, user=Depends(principal)):
    if user["role"] != "root":
        raise HTTPException(403, "Administração global necessária")
    if set(body.permissions) - set(PERMISSIONS) or "roles.manage" in body.permissions:
        raise HTTPException(422, "Permissão não atribuível")
    with transaction() as c:
        c.execute(
            "INSERT INTO roles(name,permissions) VALUES(%s,%s)",
            (body.name, body.permissions),
        )
        event(c, "roles.create", user["id"], role=body.name)
    return body


@router.patch("/roles/{name}")
def update_role(
    name: str, body: Role, if_match: int = Header(gt=0), user=Depends(principal)
):
    if user["role"] != "root":
        raise HTTPException(403, "Administração global necessária")
    if (
        name in ("root", "admin", "leitor")
        or body.name != name
        or set(body.permissions) - set(PERMISSIONS[:-1])
    ):
        raise HTTPException(422, "Papel ou permissão protegida")
    with transaction() as c:
        c.execute("SELECT pg_advisory_xact_lock(7342342)")
        row = c.execute(
            "UPDATE roles SET permissions=%s,revision=revision+1 WHERE name=%s AND revision=%s RETURNING *",
            (body.permissions, name, if_match),
        ).fetchone()
        if not row:
            raise HTTPException(409, "Papel alterado")
        c.execute(
            "DELETE FROM sessions WHERE account IN (SELECT id FROM users WHERE role=%s)",
            (name,),
        )
        event(c, "roles.update", user["id"], role=name, version=row["revision"])
        return row


@router.delete("/roles/{name}")
def retire_role(name: str, if_match: int = Header(gt=0), user=Depends(principal)):
    if user["role"] != "root":
        raise HTTPException(403, "Administração global necessária")
    if name in ("root", "admin", "leitor"):
        raise HTTPException(422, "Papel protegido")
    with transaction() as c:
        row = c.execute(
            "SELECT revision FROM roles WHERE name=%s FOR UPDATE", (name,)
        ).fetchone()
        if not row or row["revision"] != if_match:
            raise HTTPException(409, "Papel alterado")
        count = c.execute(
            "SELECT count(*) AS n FROM users WHERE role=%s", (name,)
        ).fetchone()["n"]
        if count:
            raise HTTPException(409, f"Papel vinculado a {count} usuário(s)")
        c.execute("DELETE FROM roles WHERE name=%s", (name,))
        event(c, "roles.retire", user["id"], role=name)
        return {"removed": True}


@router.delete("/users/{account}")
def disable_account(
    account: UUID, if_match: int = Header(gt=0), user=Depends(principal)
):
    require(user, "users.manage")
    with transaction() as c:
        row = c.execute("SELECT * FROM users WHERE id=%s", (account,)).fetchone()
        if not row:
            raise HTTPException(404, "Usuário indisponível")
        authorize_account(c, user, row["role"], row["scopes"])
    body = Account(
        email=row["email"],
        name=row["name"],
        role=row["role"],
        scopes=row["scopes"],
        active=False,
    )
    return change_account(account, body, if_match, user)
