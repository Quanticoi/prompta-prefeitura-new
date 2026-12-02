"""Diagnostica somente as fontes de download dos diarios oficiais.

Uso:
    python dev/diagnose_diarios.py
    python dev/diagnose_diarios.py --date 2026-07-13
    python dev/diagnose_diarios.py --date 2026-07-13 --inlabs
"""

from __future__ import annotations

import argparse
import io
import os
import zipfile
from datetime import date, datetime
from zoneinfo import ZoneInfo

import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv


TIMEOUT_SECONDS = 45
USER_AGENT = "FSB-Automation-Diagnostics/1.0 (+https://fsb.com.br)"


def response_summary(label: str, response: requests.Response) -> None:
    content_type = response.headers.get("content-type", "not informed")
    print(f"{label}: HTTP {response.status_code}; {content_type}; {len(response.content)} bytes")
    print(f"  URL final: {response.url}")


def diagnose_prefeitura(session: requests.Session, target_date: date) -> bool:
    formatted_date = target_date.strftime("%d/%m/%Y")
    url = (
        "https://diariooficial.prefeitura.sp.gov.br/"
        "md_epubli_controlador.php"
        f"?acao=edicao_consultar&formato=O&dta={formatted_date}"
    )
    response = session.get(url, timeout=TIMEOUT_SECONDS)
    response_summary("Prefeitura SP", response)
    response.raise_for_status()

    soup = BeautifulSoup(response.text, "html.parser")
    publications = soup.select("article.publicacao")
    print(f"  Publicacoes HTML encontradas: {len(publications)}")
    if publications:
        print("  Resultado: fonte HTML valida")
        return True

    legacy_url = (
        "https://arquip.prefeitura.sp.gov.br/Assets/diario_aberto/json/"
        f"{target_date.strftime('%d%m%Y')}.json"
    )
    legacy = session.get(legacy_url, timeout=TIMEOUT_SECONDS)
    response_summary("Prefeitura SP (JSON legado)", legacy)
    if not legacy.ok:
        print("  Resultado: sem publicacoes no HTML e fallback legado indisponivel")
        return False

    try:
        records = legacy.json()
    except ValueError:
        print("  Resultado: fallback legado nao retornou JSON valido")
        return False

    print(f"  Publicacoes JSON encontradas: {len(records) if isinstance(records, list) else 'formato invalido'}")
    return isinstance(records, list) and bool(records)


def diagnose_dou(session: requests.Session, target_date: date, login: str, password: str) -> bool:
    if not login or not password:
        print("DOU: INLABS_USER/INLABS_PASSWORD ausentes; login nao testado.")
        return False

    login_response = session.post(
        "https://inlabs.in.gov.br/logar.php",
        data={"email": login, "password": password},
        timeout=TIMEOUT_SECONDS,
    )
    response_summary("DOU login", login_response)
    login_response.raise_for_status()
    if "inlabs_session_cookie" not in session.cookies:
        print("  Resultado: login nao forneceu o cookie de sessao esperado")
        return False

    iso_date = target_date.isoformat()
    filename = f"{iso_date}-DO1.zip"
    download = session.get(
        f"https://inlabs.in.gov.br/index.php?p={iso_date}&dl={filename}",
        timeout=TIMEOUT_SECONDS,
    )
    response_summary("DOU DO1", download)
    download.raise_for_status()
    if not zipfile.is_zipfile(io.BytesIO(download.content)):
        print("  Resultado: servidor retornou conteudo que nao e ZIP")
        return False

    with zipfile.ZipFile(io.BytesIO(download.content)) as archive:
        xml_count = sum(name.lower().endswith(".xml") for name in archive.namelist())
    print(f"  XMLs no ZIP: {xml_count}")
    return xml_count > 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", type=date.fromisoformat)
    parser.add_argument("--inlabs", action="store_true", help="Testa login e download do DOU.")
    args = parser.parse_args()

    load_dotenv()
    target_date = args.date or datetime.now(ZoneInfo("America/Sao_Paulo")).date()
    print(f"Data de consulta: {target_date.isoformat()}")
    session = requests.Session()
    session.headers["User-Agent"] = USER_AGENT

    try:
        prefeitura_ok = diagnose_prefeitura(session, target_date)
    except requests.RequestException as exc:
        print(f"Prefeitura SP: falha de rede/HTTP: {exc}")
        prefeitura_ok = False

    dou_ok = True
    if args.inlabs:
        try:
            dou_ok = diagnose_dou(
                session,
                target_date,
                os.getenv("INLABS_USER", ""),
                os.getenv("INLABS_PASSWORD", ""),
            )
        except requests.RequestException as exc:
            print(f"DOU: falha de rede/HTTP: {exc}")
            dou_ok = False

    return 0 if prefeitura_ok and dou_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
