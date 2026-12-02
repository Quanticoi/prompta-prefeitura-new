"""Revalida cobertura, contagens e artefatos reais preservados, sem rede/SMTP."""
import json
import sys
from email import policy
from email.parser import BytesParser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import relatorio_ssp as r


def main():
    pasta = Path(sys.argv[1]).resolve()
    config = r.carregar_config()
    candidatos = json.loads((pasta / 'candidatos.json').read_text(encoding='utf-8'))
    analises = r.validar_resposta((pasta / 'analises.json').read_text(encoding='utf-8'), candidatos, config)
    datas = {c['data_edicao'] for c in candidatos}
    assert len(datas) == 1
    data = datas.pop()
    boletim = r.montar_boletim(candidatos, analises, data, config)
    texto, html = r.renderizar(boletim, config)
    assert (pasta / 'preview.txt').read_text(encoding='utf-8') == texto
    assert (pasta / 'preview.html').read_text(encoding='utf-8') == html
    mime = BytesParser(policy=policy.default).parsebytes((pasta / 'preview.eml').read_bytes())
    assert mime.get_content_type() == 'multipart/alternative'
    partes = list(mime.iter_parts())
    assert [p.get_content_type() for p in partes] == ['text/plain', 'text/html']
    assert [p.get_payload(decode=True).decode('utf-8') for p in partes] == [texto, html]
    assert str(mime['To']) == 'rui.lima@fsbholding.com.br'
    assert str(mime['Subject']) == 'Análise do Diário Oficial | SSP-SP - ' + r.datetime.strptime(data, '%Y-%m-%d').strftime('%d/%m/%Y')
    publicados = [ident for itens in boletim['secoes'].values() for item in itens for ident in item['ids_membros']]
    incluidos = {a['id'] for a in analises if a['incluir']}
    assert set(publicados) == incluidos and len(publicados) == len(incluidos)
    links = {url for itens in boletim['secoes'].values() for item in itens for url, _ in r.destinos(item['fontes'], config)}
    resultado = {
        'data_edicao': data, 'candidatos': len(candidatos), 'analisados': len(analises),
        'incluidos': len(incluidos), 'excluidos': len(analises) - len(incluidos),
        'maior_resumo_caracteres': max((len(a['resumo']) for a in analises if a['incluir']), default=0),
        'total_bullets': sum(len(itens) for itens in boletim['secoes'].values()),
        'bullets_por_secao': {s: len(itens) for s, itens in boletim['secoes'].items()},
        'grupos': [{k: item[k] for k in ('resumo', 'quantidade', 'unidade_contagem', 'ids_membros')}
                   for item in boletim['secoes']['processos']],
        'links_unicos': len(links), 'mime_html_texto_identicos': True,
        'smtp': 'simulado; nenhum envio',
        'limites': 'Validação automática não substitui homologação editorial nem abertura em cliente de e-mail.',
    }
    (pasta / 'auditoria.json').write_text(json.dumps(resultado, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(resultado, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
