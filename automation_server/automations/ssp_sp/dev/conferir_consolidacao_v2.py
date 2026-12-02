"""Replay editorial local das decisões salvas. Não utiliza rede."""
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from relatorio_ssp import carregar_config, montar_boletim, renderizar


def ler(path):
    return json.loads(path.read_text(encoding='utf-8'))


def previa(origem, destino):
    config = carregar_config()
    cs = ler(origem / 'candidatos.json')
    aa = ler(origem / 'analises.json')
    boletim = montar_boletim(cs, aa, cs[0]['data_edicao'], config)
    destino.mkdir(parents=True, exist_ok=True)
    for nome, texto in zip(('depois.txt', 'depois.html'), renderizar(boletim, config)):
        (destino / nome).write_text(texto, encoding='utf-8')
    rows = boletim['rastreio']
    with (destino / 'rastreio.csv').open('w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        for row in rows:
            w.writerow({k:json.dumps(v,ensure_ascii=False) if isinstance(v,list) else v for k,v in row.items()})
    def totais(b):
        return {k:len(v) for k,v in b['secoes'].items()}
    antes = origem / 'boletim.json'
    if antes.exists():
        anterior = ler(antes)
        (destino/'antes.txt').write_text(renderizar(anterior,config)[0],encoding='utf-8')
        print('Antes',totais(anterior))
    print('Depois',totais(boletim))
    print('Topo',[x['resumo'] for x in boletim['secoes']['destaques']])
    print('IDs',len(rows),'incluídos',sum(r['incluir'] for r in rows))
    print('Retirados',sum(a['incluir'] for a in aa)-sum(r['incluir'] for r in rows))


if __name__ == '__main__':
    previa(Path(sys.argv[1]), Path(sys.argv[2]))
