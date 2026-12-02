"""Diagnóstico offline das respostas reais já recebidas; nenhuma nova geração."""
import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import analise_unica as u
import relatorio_ssp as r

cs = json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))
config = r.carregar_config()
_, origens, mapas = u.preparar(cs)
aprovados, erros = {}, {}
pasta = Path(sys.argv[2])
for arquivo in sorted(pasta.glob('resposta-*.json'), key=lambda p: int(p.stem.split('-')[1])):
    prompt = (pasta / arquivo.name.replace('resposta-', 'prompt-').replace('.json', '.txt')).read_text(encoding='utf-8')
    registros = json.JSONDecoder().raw_decode(prompt.split('PUBLICAÇÕES SELECIONADAS\n')[1])[0]
    try:
        decisoes = u.expandir(arquivo.read_text(encoding='utf-8'), {c['ref'] for c in registros})
    except r.ErroRelatorio as exc:
        print(arquivo.name, str(exc)); continue
    for ref, itens in decisoes.items():
        if ref in aprovados: continue
        try:
            if len(itens) != 1: raise r.ErroRelatorio('ausente/duplicado')
            tipo, dados = itens[0]
            aprovados[ref] = u.materializar(tipo, dados, origens[ref], mapas[ref], config)
            erros.pop(ref, None)
        except r.ErroRelatorio as exc:
            erros[ref] = str(exc.__cause__ or exc)
print(json.dumps({'aprovados': len(aprovados), 'erros': erros,
    'sem_resposta': sorted(set(origens) - set(aprovados) - set(erros))}, ensure_ascii=False, indent=2))
if len(sys.argv) > 3:
    if len(aprovados) != len(cs) or erros:
        raise SystemExit('Prévia recusada: cobertura incompleta.')
    destino = Path(sys.argv[3])
    destino.mkdir(parents=True, exist_ok=True)
    analises = [aprovados[ref] for ref in sorted(aprovados)]
    boletim = r.montar_boletim(cs, analises, cs[0]['data_edicao'], config)
    texto, html = r.renderizar(boletim, config)
    for nome, conteudo in [('preview.txt', texto), ('preview.html', html),
                           ('analises.json', r.serializar(analises)), ('boletim.json', r.serializar(boletim))]:
        (destino / nome).write_text(conteudo, encoding='utf-8')
    print(json.dumps({'incluidos': sum(a['incluir'] for a in analises),
        'bullets': sum(map(len, boletim['secoes'].values())), 'smtp': False}))
