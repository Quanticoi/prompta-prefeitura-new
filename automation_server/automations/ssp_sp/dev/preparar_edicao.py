"""Copia PDFs já baixados e suas origens para dev/edicoes, sem rede ou envio.

Uso: python dev/preparar_edicao.py tests/evidencias/nova_execucao/20261116
"""
import argparse
import hashlib
import json
import shutil
from datetime import datetime
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('origem', type=Path)
    args = parser.parse_args()
    origem = args.origem.resolve()
    data = datetime.strptime(origem.name, '%Y%m%d').strftime('%Y-%m-%d')
    destino = Path(__file__).resolve().parent / 'edicoes' / origem.name
    if destino.exists():
        raise SystemExit('Edição já preservada: ' + str(destino))
    resultado = json.loads((origem / 'resultado.json').read_text(encoding='utf-8'))
    candidatos = json.loads((origem / 'candidatos.json').read_text(encoding='utf-8'))
    fontes = {f['url_pdf']: f for c in candidatos for f in c['fontes']}
    entradas = []
    for pdf in resultado['pdfs']:
        if pdf['url'] not in fontes:
            continue
        arquivo = origem / pdf['arquivo']
        if arquivo.name != pdf['arquivo'] or arquivo.stat().st_size != pdf['bytes']:
            raise ValueError('Arquivo inválido: ' + str(arquivo))
        entradas.append({'arquivo': arquivo.name, 'bytes': arquivo.stat().st_size,
                         'sha256': hashlib.sha256(arquivo.read_bytes()).hexdigest(),
                         'origem': fontes[pdf['url']]})
    if len(entradas) != 4:
        raise ValueError('Esperados os quatro cadernos processados pelo SSP')
    destino.mkdir(parents=True)
    for e in entradas:
        shutil.copy2(origem / e['arquivo'], destino / e['arquivo'])
    (destino / 'resultado.json').write_text(json.dumps(resultado, ensure_ascii=False, indent=2), encoding='utf-8')
    (destino / 'coleta-local.json').write_text(json.dumps(
        {'data_edicao': data, 'pdfs': entradas}, ensure_ascii=False, indent=2), encoding='utf-8')
    if (origem / 'cache-modelo').is_dir():
        shutil.copytree(origem / 'cache-modelo', destino / 'cache-modelo')
    print(f'Edição preservada em {destino}: {len(entradas)} PDFs, com origens e SHA-256.')
    print('O cache serve para reprodução offline; não representa uma nova análise do Gemini.')


if __name__ == '__main__':
    main()
