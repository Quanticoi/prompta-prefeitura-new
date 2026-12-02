"""Importação auditável e seleção determinística por perfil."""

import csv
import hashlib
import io
import json
import math
import os
import re
import unicodedata
from collections import defaultdict
from email.errors import HeaderParseError
from email.headerregistry import Address
from pathlib import Path

from core.jobs import AUTOMATION_JOBS

SERVER = Path(__file__).resolve().parents[2]
PILOT = "rui.lima@fsbholding.com.br"
PARSER_VERSION = "act-pages-v2"
SOURCES = {
    "ssp_sp": "DOE-SP",
    "governo_sp": "DOE-SP",
    "governo_federal": "INLABS",
    "dou_seta": "INLABS",
    "automacao_rj": "IOERJ",
    "pref_saquarema": "DOS Saquarema",
    "prefeitura_diario": "ARQUIP",
    "prefeitura_diario_teste": "ARQUIP",
}


def installation_mode():
    mode = os.getenv("PRODUCT_RUN_MODE", "homologacao")
    if mode not in ("producao", "homologacao"):
        raise ValueError("Modalidade da instalação inválida")
    return mode


def effective_recipients(c, journal, mode):
    if mode == "homologacao":
        return [PILOT]
    if mode != "producao" or installation_mode() != "producao":
        raise ValueError("Esta instalação permite apenas homologação")
    return [
        row["email"]
        for row in c.execute(
            """SELECT DISTINCT lower(u.email) AS email FROM users u JOIN roles r ON r.name=u.role
           WHERE u.active AND 'history.read'=ANY(r.permissions)
             AND (u.role='root' OR %s=ANY(u.scopes)) ORDER BY email""",
            (journal,),
        )
    ]


def valid_mailbox(value):
    if (
        not isinstance(value, str)
        or not value
        or any(ord(ch) < 32 or ord(ch) == 127 for ch in value)
    ):
        return False
    try:
        address = Address(addr_spec=value)
        return bool(address.username and address.domain and address.addr_spec == value)
    except (HeaderParseError, ValueError, IndexError):
        return False


def validate_envelope(artifact, run, version, mode, eligible=None):
    fields = {
        "contract",
        "run",
        "version",
        "from",
        "to",
        "cc",
        "bcc",
        "attachments",
        "subject",
        "html",
        "text",
        "items",
    }
    if (
        set(artifact) != fields
        or artifact["contract"] != 1
        or artifact["run"] != str(run)
        or artifact["version"] != version
        or any(artifact[k] != [] for k in ("cc", "bcc", "attachments"))
    ):
        raise ValueError("Envelope da versão inválido")
    destinations = artifact["to"]
    if (
        not isinstance(destinations, list)
        or not destinations
        or not all(valid_mailbox(value) for value in destinations)
        or len(set(destinations)) != len(destinations)
        or mode not in ("homologacao", "producao")
        or (mode == "homologacao" and destinations != [PILOT])
        or (eligible is not None and not set(destinations).issubset(eligible))
    ):
        raise ValueError(
            "Destinatários inválidos ou com acesso revogado. Gere uma nova prévia."
        )
    sender, subject = artifact["from"], artifact["subject"]
    if any(
        not isinstance(header, str)
        or not header
        or any(ord(ch) < 32 or ord(ch) == 127 for ch in header)
        for header in (sender, subject)
    ):
        raise ValueError("Cabeçalho inválido")
    if not valid_mailbox(sender):
        raise ValueError("Remetente inválido")


def digest(value):
    data = json.dumps(
        value,
        sort_keys=True,
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(data.encode()).hexdigest()


def normalize(value):
    text = unicodedata.normalize("NFKD", value.casefold())
    return " ".join(
        re.findall(r"[^\W_]+", "".join(c for c in text if not unicodedata.combining(c)))
    )


def import_csv(path):
    data = path.read_bytes()
    encoding = "utf-8-sig"
    try:
        content = data.decode(encoding)
    except UnicodeDecodeError:
        encoding = "cp1252"
        content = data.decode(encoding)
    reader = csv.reader(io.StringIO(content), delimiter=";", strict=True)
    headers = next(reader, [])
    width = len(headers)
    if width not in (3, 5):
        raise ValueError(f"{path.name}: cabeçalho inválido")
    rows, errors = [], []
    for row in reader:
        if not any(row):
            continue
        try:
            if len(row) != width or not normalize(row[0]):
                raise ValueError("termo ausente ou largura inválida")
            weight = float(row[1 if width == 3 else 2].replace(",", "."))
            if not math.isfinite(weight):
                raise ValueError("peso inválido")
            rows.append(
                {
                    "id": str(reader.line_num),
                    "term": row[0].strip(),
                    "weight": weight,
                    "category": row[2 if width == 3 else 1].strip(),
                    "context": row[3:],
                }
            )
        except ValueError as exc:
            errors.append({"line": reader.line_num, "error": str(exc)})
    return rows, {
        "file": path.name,
        "sha256": hashlib.sha256(data).hexdigest(),
        "encoding": encoding,
        "columns": headers,
        "rows": len(rows) + len(errors),
        "errors": errors,
    }


def inventory():
    for job in AUTOMATION_JOBS:
        rules, manifest = import_csv(job.folder_path(SERVER) / job.csv_file)
        yield job, rules, manifest


def select(journal, rules, text):
    normalized = " " + normalize(text) + " "
    hits = [r for r in rules if " " + normalize(r["term"]) + " " in normalized]
    scores = defaultdict(float)
    for rule in hits:
        scores[normalize(rule["category"])] += rule["weight"]
    if journal == "ssp_sp":
        passed = any(r["weight"] >= 3 for r in hits)
    elif journal.startswith("prefeitura_"):
        passed = (
            sum(r["weight"] for r in hits) >= 15
            and sum(min(r["weight"], 0) for r in hits) > -10
        )
    elif journal == "governo_sp":
        passed = any(
            score >= (3 if category == "pontos sensiveis" else 1)
            for category, score in scores.items()
            if category != "descarte"
        )
    else:
        federal = journal in ("governo_federal", "dou_seta")
        passed = scores["crise"] >= (20 if federal else 15) or scores[
            "propositiva"
        ] >= (25 if federal else 20)
        if journal == "dou_seta":
            signals = (
                "investig",
                "apura",
                "fiscaliza",
                "auditoria",
                "irregular",
                "sancao",
                "penalidade",
                "responsabiliza",
                "processo administrativo",
                "agu",
                "cgu",
                "tcu",
                "comissao",
                "comite",
                "grupo de trabalho",
                "forca tarefa",
                "instituir",
                "designar",
                "nomear",
                "membros",
            )
            context = any(
                x in normalized for x in ("energia", "distribuicao", "concessionaria")
            )
            passed = passed and (
                " enel " in normalized
                or context
                and any(x in normalized for x in signals)
            )
    return {
        "selected": bool(passed and scores.get("descarte", 0) > -10),
        "matches": [r["id"] for r in hits],
        "scores": dict(scores),
    }
