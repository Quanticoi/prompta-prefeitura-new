"""Worker de integração. Somente as bordas de fonte e modelo são substituídas."""

from prompta import worker
from prompta.editorial import Draft, Topic, Quality, build_report
from prompta.sources import ADAPTERS


def fixture(source):
    if source.edition.isoformat() != "2026-11-27":
        raise ValueError("Fixture disponível somente para 27/11/2026")
    text = (
        "Secretaria da Segurança Pública e Polícia Civil. ENEL. Investigação e auditoria de energia. "
        "Programa Conexão Universitária, plano nacional, política nacional, financiamento. "
        "Contrato público de execução para projeto de cultura e economia criativa e programa municipal."
        " Edital de fomento do grupo de trabalho para o VLT e o BRT."
    )
    url = "https://example.invalid/edicao/2026-11-27"
    key = source.record("Amostra de integração", url, text.encode())
    source.act(key, "Publicação de teste", text, url, 1)


def simulated(run, agent, prompt, data, schema):
    if schema == Quality:
        return Quality(passed=True, findings=[])
    return Draft(
        items=[
            Topic(title=act["title"], summary=act["text"][:2400], ids=[act["id"]])
            for act in data
        ],
        excluded=[],
    )


ADAPTERS.update(dict.fromkeys(ADAPTERS, fixture))
worker.build_report = lambda row, candidates: build_report(row, candidates, simulated)
app = worker.app
