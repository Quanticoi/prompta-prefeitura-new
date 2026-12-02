from __future__ import annotations

from collections.abc import Iterable


def _name_from_email(email: str) -> str:
    local = email.split("@", 1)[0].replace(".", " ").replace("_", " ")
    return " ".join(part.capitalize() for part in local.split() if part) or email


def _rows(emails: Iterable[str], list_number: int = 1, area: str = "Nao informado") -> list[dict[str, object]]:
    return [
        {
            "name": _name_from_email(email),
            "email": email,
            "area": area,
            "list_number": list_number,
        }
        for email in emails
    ]


DEFAULT_RECIPIENTS: dict[str, list[dict[str, object]]] = {
    "governo_federal": _rows(
        [
            "marcelo.sousa@fsbcomunicacao.com.br",
            "amanda.costa@fsbcomunicacao.com.br",
            "werveson.ferreira@fsbcomunicacao.com.br",
            "neyfla.garcia@fsbcomunicacao.com.br",
            "priscila.lambert@fsbcomunicacao.com.br",
            "newton.palma@fsb.com.br",
            "vitor.marques@fsbcomunicacao.com.br",
            "rui.lima@fsbholding.com.br",
            "vital.neto@fsbcomunicacao.com.br",
            "karina.ferreira@fsbcomunicacao.com.br",
            "livia.nascimento@fsbcomunicacao.com.br",
            "pedro.caramuru@setafsb.com.br",
        ]
    ),
    "governo_sp": _rows(
        [
            "isabela.salgueiro@fsbcomunicacao.com.br",
            "paula.pereira@fsbcomunicacao.com.br",
            "vital.neto@fsbcomunicacao.com.br",
            "rui.lima@fsbholding.com.br",
            "karina.ferreira@fsbcomunicacao.com.br",
            "pedro.caramuru@setafsb.com.br",
        ]
    ),
    "automacao_rj": _rows(
        [
            "catalina.arica@fsbcomunicacao.com.br",
            "flavia.duarte@fsbcomunicacao.com.br",
            "joao.vitor@fsbcomunicacao.com.br",
            "andre.nunes@fsbcomunicacao.com.br",
            "vital.neto@fsbcomunicacao.com.br",
            "rui.lima@fsbholding.com.br",
            "karina.ferreira@fsbcomunicacao.com.br",
            "pedro.caramuru@setafsb.com.br",
        ]
    ),
    "pref_saquarema": _rows(
        [
            "rui.lima@fsbholding.com.br",
            "vitor.bertini@fsb.com.br",
        ]
    ),
    "prefeitura_diario": _rows(
        [
            "prefsp@fsbcomunicacao.com.br",
            "brsouza@prefeitura.sp.gov.br",
            "acsouza@prefeitura.sp.gov.br",
            "fbonadirman@prefeitura.sp.gov.br",
            "rui.lima@fsbholding.com.br",
            "analise.prefsp@fsbcomunicacao.com.br",
            "pedro.caramuru@setafsb.com.br",
        ],
        list_number=1,
    )
    + _rows(
        [
            "flaviofreire@PREFEITURA.SP.GOV.BR",
            "affonsoprado@PREFEITURA.SP.GOV.BR",
            "bastos.ro@gmail.com",
            "rodrigobastos@PREFEITURA.SP.GOV.BR",
            "npalma@PREFEITURA.SP.GOV.BR",
        "fabioportela@PREFEITURA.SP.GOV.BR",
        ],
        list_number=2,
    ),
    "dou_seta": _rows(
        [
            "pedro.caramuru@setafsb.com.br",
            "rui.lima@fsbholding.com.br",
        ]
    ),
}