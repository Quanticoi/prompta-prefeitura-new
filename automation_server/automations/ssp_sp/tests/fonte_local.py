"""Catálogo preservado para testes, sem consulta à API do Diário Oficial."""
import hashlib
import json
from urllib.parse import parse_qs


def preparar_coleta_local(ssp, pasta):
    manifesto = json.loads((pasta / 'coleta-local.json').read_text(encoding='utf-8'))
    data = manifesto['data_edicao']
    entradas = manifesto['pdfs']
    esperados = {data.replace('-', '') + sufixo for sufixo in ssp.TARGET_SUFFIXES}
    if {e['arquivo'] for e in entradas} != esperados or len(entradas) != len(esperados):
        raise ValueError('Manifesto deve conter exatamente os quatro cadernos SSP')
    journals, sections, urls = {}, {}, {}
    for e in entradas:
        arquivo = pasta / e['arquivo']
        if arquivo.name != e['arquivo'] or arquivo.parent != pasta:
            raise ValueError('Nome de arquivo inválido')
        if arquivo.stat().st_size != e['bytes'] or hashlib.sha256(arquivo.read_bytes()).hexdigest() != e['sha256']:
            raise ValueError('PDF diverge do manifesto: ' + e['arquivo'])
        origem = e['origem']
        journal, section = origem['caderno'].split(' – ', 1)
        jid, sid = origem['journal_id'], origem['section_id']
        journals[jid] = {'id': jid, 'name': journal}
        sections.setdefault(jid, []).append({'id': sid, 'name': section})
        urls[(jid, sid)] = origem['url_pdf']

    def api(url):
        base, query = url.split('?', 1)
        params = parse_qs(query)
        if params.get('date') != [data]:
            raise ValueError('Data diferente do diário preservado')
        if base == ssp.BASE_URL_JOURNALS:
            return {'items': list(journals.values())}
        if base == ssp.BASE_URL_SECTIONS:
            return {'items': sections[params['journalId'][0]]}
        raise AssertionError('Consulta não prevista no catálogo local')

    def url_edicao(journal, section, data_edicao, obrigatorio):
        if data_edicao != data:
            raise ValueError('Data diferente do diário preservado')
        return urls[(journal['id'], section['id'])]

    return api, url_edicao
