"""Coleta por data. Os scripts legados de execução nunca são importados."""

import base64
import hashlib
import io
import os
import re
import tempfile
import zipfile
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import requests
from bs4 import BeautifulSoup
from defusedxml import ElementTree

MAX_BYTES = 128 * 1024 * 1024
SECTIONS = {
    ("Executivo", "Atos de Gestão e Despesas"),
    ("Executivo", "Atos de Pessoal"),
    ("Executivo", "Atos Normativos"),
    ("Legislativo", "Atos Legislativos e Parlamentares da Assembleia"),
}
MONTHS = "janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro".split()


class MissingEdition(Exception):
    """Ausência confirmada em uma fonte com contrato de edição por data."""


def trusted_url(url, domains):
    parts = urlsplit(url)
    if (
        parts.scheme != "https"
        or parts.username
        or parts.password
        or not any(
            parts.hostname == host or (parts.hostname or "").endswith("." + host)
            for host in domains
        )
    ):
        raise ValueError("Destino de coleta fora do perfil")
    return url


def download(session, url, domains, *, missing=False):
    for _ in range(5):
        with session.get(
            trusted_url(url, domains),
            stream=True,
            timeout=(12, 90),
            allow_redirects=False,
        ) as response:
            if response.is_redirect:
                url = urljoin(url, response.headers["Location"])
                continue
            if missing and response.status_code == 404:
                raise MissingEdition()
            response.raise_for_status()
            raw = bytearray()
            for chunk in response.iter_content(65536):
                if len(raw) + len(chunk) > MAX_BYTES:
                    raise ValueError("Arquivo excede o limite")
                raw.extend(chunk)
            return bytes(raw)
    raise ValueError("Redirecionamentos excedidos")


class Collection:
    def __init__(self, journal, edition, archive):
        self.journal, self.edition, self.archive = journal, edition, archive
        self.files, self.acts = [], []
        self.session = requests.Session()

    def record(self, label, url, data):
        key = hashlib.sha256(data).hexdigest()
        self.archive(key, data)
        self.files.append(
            {"section": label, "url": url, "sha256": key, "bytes": len(data)}
        )
        return key

    def act(self, key, title, text, url, page=None, unit="", reference=""):
        if not text.strip():
            raise ValueError("Publicação sem conteúdo")
        self.acts.append(
            {
                "id": str(len(self.acts) + 1),
                "title": title,
                "text": text,
                "url": url,
                "page": page,
                "unit": unit,
                "artifact": key,
                "reference": reference,
            }
        )


def federal(c):
    host = "https://inlabs.in.gov.br"
    with c.session.post(
        host + "/logar.php",
        data={
            "email": os.environ["INLABS_USER"],
            "password": os.environ["INLABS_PASSWORD"],
        },
        timeout=30,
        allow_redirects=False,
    ) as res:
        res.raise_for_status()
    if not c.session.cookies.get("inlabs_session_cookie"):
        raise ValueError("Autenticação INLABS recusada")
    url = f"{host}/index.php?p={c.edition}&dl={c.edition}-DO1.zip"
    data = download(c.session, url, ["inlabs.in.gov.br"], missing=True)
    key = c.record("DO1", url, data)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        files = [f for f in archive.infolist() if f.filename.lower().endswith(".xml")]
        if not files or sum(f.file_size for f in files) > MAX_BYTES * 4:
            raise ValueError("Conteúdo XML ausente ou excede o limite")
        for f in files:
            article = ElementTree.fromstring(archive.read(f)).find("article")
            if (
                article is None
                or datetime.strptime(article.attrib["pubDate"], "%d/%m/%Y").date()
                != c.edition
            ):
                raise ValueError("Data do XML divergente")
            text = BeautifulSoup(
                article.findtext("body/Texto") or "", "html.parser"
            ).get_text(" ", strip=True)
            c.act(
                key,
                article.findtext("body/Identifica") or article.get("name", ""),
                text,
                article.get("pdfPage") or url,
                article.get("numberPage"),
                article.get("artCategory", ""),
                f.filename,
            )


def estadual(c):
    import json
    from automations.ssp_sp.parser_doe import processar_pdf_para_tabela

    host = "https://do-api-web-search.doe.sp.gov.br/v2/"
    domains = ["doe.sp.gov.br", "diariooficial.sp.gov.br"]
    journals = json.loads(
        download(c.session, host + f"journals?date={c.edition}", domains)
    )["items"]
    if journals == []:
        raise MissingEdition()
    for journal in journals:
        sections = json.loads(
            download(
                c.session,
                host + f"sections?journalId={journal['id']}&date={c.edition}",
                domains,
            )
        )["items"]
        if not sections:
            raise ValueError("Listagem de cadernos incompleta")
        for section in sections:
            if (journal["name"], section["name"]) not in SECTIONS:
                continue
            api = (
                "https://do-api-publication-pdf.doe.sp.gov.br/v1/editions/url"
                f"?JournalId={journal['id']}&RootSectionId={section['id']}&EditionDate={c.edition}"
            )
            url = json.loads(download(c.session, api, domains))["url"]
            if url.startswith("http://do-api-publication-pdf.doe.sp.gov.br/"):
                url = "https://" + url.removeprefix("http://")
            data = download(c.session, url, domains)
            key = c.record(journal["name"] + " / " + section["name"], url, data)
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "edicao.pdf"
                path.write_bytes(data)
                frame = processar_pdf_para_tabela(str(path))
            if frame.empty:
                raise ValueError("Caderno sem atos extraídos")
            for row, origin in zip(
                frame.fillna("").to_dict("records"), frame.attrs["origens"], strict=True
            ):
                c.act(
                    key,
                    row["Nome_decisao"],
                    row["Texto"],
                    url,
                    origin["_pagina_inicio"],
                    row["ÓRGÃO"] + " " + row["SETOR-ÓRGÃO"],
                )


def prefeitura(c):
    url = (
        "https://diariooficial.prefeitura.sp.gov.br/md_epubli_controlador.php?"
        f"acao=edicao_consultar&formato=O&dta={c.edition:%d/%m/%Y}"
    )
    try:
        data = download(c.session, url, ["prefeitura.sp.gov.br"])
    except requests.HTTPError as exc:
        if exc.response.status_code not in (403, 404, 410, 503):
            raise
        data = b""
    soup = BeautifulSoup(data, "html.parser")
    nodes = soup.select("article.publicacao")
    # O site pode devolver a última edição. Aceitar somente data da identificação da edição.
    heading = " ".join(
        node.get_text(" ", strip=True)
        for node in soup.select("title,h1,h2,.cabecalho")
        if not node.find_parent("article")
    )
    if nodes and c.edition.strftime("%d/%m/%Y") in heading:
        key = c.record("Diário Aberto", url, data)
        for node in nodes:
            title = node.select_one(".tipoDocumento")
            content = node.select_one(".conteudo")
            if not title or not content:
                raise ValueError("Publicação municipal incompleta")
            c.act(
                key,
                title.get_text(" ", strip=True),
                content.get_text(" ", strip=True),
                url,
            )
        return
    import json

    legacy = f"https://arquip.prefeitura.sp.gov.br/Assets/diario_aberto/json/{c.edition:%d%m%Y}.json"
    # Um 404 do acervo legado não comprova ausência no portal atual.
    raw = download(c.session, legacy, ["prefeitura.sp.gov.br"])
    rows = json.loads(raw)
    if not isinstance(rows, list) or not rows:
        raise ValueError("Edição municipal sem comprovação")
    key = c.record("ARQUIP JSON", legacy, raw)
    for row in rows:
        text = BeautifulSoup(row["conteudo"], "html.parser").get_text(" ", strip=True)
        c.act(
            key,
            str(row.get("serie") or row.get("documento") or "Publicação"),
            text,
            legacy,
            unit=str(row.get("orgao") or ""),
            reference=str(row.get("documento") or ""),
        )


def pdf_acts(c, label, url, data):
    import bisect
    import html
    import fitz
    from automations.saquarema.parser_atos import tabular_dados_saquarema
    from automations.governo_rj.parser_atos import tabular_dados_rj
    from .policies import normalize

    key = c.record(label, url, data)
    tags = []
    pages = []
    with fitz.open(stream=data, filetype="pdf") as doc:
        for page in doc:
            lines = []
            for block in page.get_text("dict")["blocks"]:
                for line in block.get("lines", []):
                    for span in line["spans"]:
                        font = span["font"]
                        color = span["color"]
                        rgb = f"rgb({(color>>16)&255},{(color>>8)&255},{color&255})"
                        tags.append(
                            f'<span font="{html.escape(font)}" size="{span["size"]}" color="{rgb}" bold="{"Bold" in font}">{html.escape(span["text"])}</span>'
                        )
                        lines.append(span["text"])
            pages.append(normalize(" ".join(lines)))
    tabulate = (
        tabular_dados_rj if c.journal == "automacao_rj" else tabular_dados_saquarema
    )
    frame = tabulate("\n".join(tags))
    if frame.empty:
        raise ValueError("Caderno sem atos extraídos")
    body = " ".join(pages)
    ends = []
    pos = 0
    for text in pages:
        pos += len(text) + 1
        ends.append(pos)
    cursor = 0
    for item in frame.fillna("").to_dict("records"):
        title = item["Nome_decisao"]
        needle = normalize(html.unescape(title))
        start = body.find(needle, cursor) if needle else -1
        if start < 0:
            raise ValueError("Referência de página não confirmada")
        cursor = start + len(needle)
        c.act(
            key,
            title,
            html.unescape(item["Texto"]) or title,
            url,
            bisect.bisect_right(ends, start) + 1,
            item.get("Órgão", "") + " " + item.get("SETOR-ÓRGÃO", ""),
        )


def saquarema(c):
    host = "https://dos.saquarema.rj.gov.br/"
    domains = ["saquarema.rj.gov.br"]
    page = BeautifulSoup(download(c.session, host, domains), "html.parser")
    dates = []
    for row in page.select("table tr"):
        cells = row.select("td")
        if len(cells) < 3:
            continue
        stamp = re.search(
            r"(\d{1,2}) de (\w+) de (\d{4})", cells[2].get_text(" ", strip=True).lower()
        )
        if not stamp:
            raise ValueError("Data de edição municipal ilegível")
        day, month, year = stamp.groups()
        actual = date(int(year), MONTHS.index(month) + 1, int(day))
        dates.append(actual)
        if actual == c.edition:
            url = urljoin(host, cells[1].find("a", href=True)["href"])
            pdf_acts(
                c, cells[0].get_text(strip=True), url, download(c.session, url, domains)
            )
    if not c.files:
        if dates and min(dates) <= c.edition <= max(dates):
            raise MissingEdition()
        raise ValueError("Data fora da cobertura da listagem")


def rio(c):
    from playwright.sync_api import sync_playwright

    host = "https://www.ioerj.com.br/portal/modules/conteudoonline/"
    day = base64.b64encode(c.edition.strftime("%Y%m%d").encode()).decode()
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.getenv("PRODUCT_CHROMIUM"))
        page = browser.new_page()
        page.route(
            "**/*",
            lambda route: route.continue_()
            if urlsplit(route.request.url).hostname
            in ("www.ioerj.com.br", "ioerj.com.br")
            else route.abort(),
        )
        response = page.goto(
            host + "do_seleciona_edicao.php?data=" + day, wait_until="domcontentloaded"
        )
        if not response or not response.ok:
            raise ValueError("Listagem IOERJ indisponível")
        links = page.get_by_role(
            "link", name=re.compile(r"Parte I \(Poder Executivo\)")
        ).all()
        if not links:
            raise ValueError("Parte I sem comprovação na data")
        urls = [urljoin(page.url, a.get_attribute("href")) for a in links]
        for url in urls:
            from playwright.sync_api import TimeoutError as BrowserTimeout

            try:
                with page.expect_response(
                    lambda response: "application/pdf"
                    in response.headers.get("content-type", "").lower(),
                    timeout=30000,
                ) as pending:
                    page.goto(
                        trusted_url(url, ["ioerj.com.br"]),
                        wait_until="domcontentloaded",
                    )
                response = pending.value
                trusted_url(response.url, ["ioerj.com.br"])
                if not response.ok:
                    raise ValueError("PDF da Parte I indisponível")
                data = response.body()
                if len(data) > MAX_BYTES or not data.startswith(b"%PDF-"):
                    raise ValueError("PDF da Parte I inválido")
            except BrowserTimeout:
                elem = page.locator(
                    "iframe[src],embed[src],object[data],a[href$='.pdf']"
                ).first
                if not elem.count():
                    raise ValueError("Visualizador sem resposta PDF")
                target = (
                    elem.get_attribute("src")
                    or elem.get_attribute("data")
                    or elem.get_attribute("href")
                )
                for cookie in page.context.cookies():
                    c.session.cookies.set(
                        cookie["name"], cookie["value"], domain=cookie["domain"]
                    )
                data = download(
                    c.session,
                    trusted_url(urljoin(url, target), ["ioerj.com.br"]),
                    ["ioerj.com.br"],
                )
            pdf_acts(c, "Parte I", host + "do_seleciona_edicao.php?data=" + day, data)


ADAPTERS = {
    "ssp_sp": estadual,
    "governo_sp": estadual,
    "governo_federal": federal,
    "dou_seta": federal,
    "prefeitura_diario": prefeitura,
    "prefeitura_diario_teste": prefeitura,
    "automacao_rj": rio,
    "pref_saquarema": saquarema,
}


def collect(journal, edition, archive):
    c = Collection(journal, edition, archive)
    with c.session:
        ADAPTERS[journal](c)
    if not c.files or not c.acts:
        raise ValueError("Cobertura ou extração incompleta")
    return {
        "actual": edition.isoformat(),
        "files": c.files,
        "publications": len(c.acts),
    }, c.acts
