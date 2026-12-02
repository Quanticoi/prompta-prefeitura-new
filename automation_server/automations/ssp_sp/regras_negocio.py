"""Seleção baseada no briefing 'Informações Diário Oficial SSP - Prompta'."""
import csv
import re
import unicodedata
from pathlib import Path


DESTINATARIOS = ["rui.lima@fsbholding.com.br"]


def normalizar(texto):
    texto = unicodedata.normalize("NFKD", str(texto))
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^a-z0-9]+", " ", texto.lower()).split())


def carregar_regras(caminho):
    with Path(caminho).open(encoding="utf-8-sig", newline="") as arquivo:
        regras = list(csv.DictReader(arquivo, delimiter=";"))
    if not regras or not {"Termo", "Forca", "Categoria"}.issubset(regras[0]):
        raise ValueError("Regras SSP ausentes ou inválidas")
    for regra in regras:
        regra["Forca"] = float(regra["Forca"])
        if not normalizar(regra["Termo"]):
            raise ValueError("Termo SSP vazio")
    return regras


def selecionar_publicacao(publicacao, regras):
    # Inclui a hierarquia do DOE: um ato de pessoal pode citar apenas um nome.
    texto = normalizar(" ".join(
        str(publicacao.get(campo, "") or "")
        for campo in ("ÓRGÃO", "SETOR-ÓRGÃO", "ÁREA-SETOR-ÓRGÃO", "Nome_decisao", "Texto")
    ))
    encontrados = [r for r in regras if re.search(
        r"(?<!\w)" + re.escape(normalizar(r["Termo"])) + r"(?!\w)", texto
    )]
    # Força 1: termos ambíguos (PM, IC, companhia, portaria...), que precisam
    # de evidência de segurança pública. Força 3: referência específica à SSP,
    # às polícias, à investigação ou aos temas de segurança do documento.
    fortes = [r for r in encontrados if r["Forca"] >= 3]
    return {
        "passou": bool(fortes),
        "categoria_gatilho": fortes[0]["Categoria"] if fortes else "",
        "termos_encontrados": ", ".join(dict.fromkeys(r["Termo"] for r in encontrados)),
    }


def preparar_contexto(registros, template, config):
    """Lotes completos com IDs; sem head(), cortes ou redu??o silenciosa."""
    from relatorio_ssp import preparar_lotes
    return preparar_lotes(registros, template, config)
