"""Sonda somente os metadados públicos do DOE; não baixa PDF, chama IA ou SMTP."""
import argparse
from datetime import datetime
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('data', help='Edição em YYYY-MM-DD')
    args = parser.parse_args()
    data = datetime.strptime(args.data, '%Y-%m-%d')
    import exec_diario_ssp as ssp

    alvos = {data.strftime('%Y%m%d') + suffix for suffix in ssp.TARGET_SUFFIXES}
    encontrados = set()
    journals = ssp.consultar_api(f'{ssp.BASE_URL_JOURNALS}?date={args.data}')['items']
    for journal in journals:
        sections = ssp.consultar_api(
            f"{ssp.BASE_URL_SECTIONS}?journalId={journal['id']}&date={args.data}")['items']
        for section in sections:
            arquivo = (f"{data:%Y%m%d}_{ssp.sanitize_filename(journal['name'])}"
                       f"_{ssp.sanitize_filename(section['name'])}.pdf")
            url = ssp.consultar_url_edicao(journal, section, args.data, arquivo in alvos)
            if url and arquivo in alvos:
                encontrados.add(arquivo)
                print(f"Caderno SSP disponível: {journal['name']} / {section['name']}")
    if encontrados != alvos:
        raise RuntimeError(f'Cadernos-alvo ausentes: {sorted(alvos - encontrados)}')
    print(f'{len(encontrados)} cadernos SSP disponíveis. Sem download, IA, SMTP ou disparo pela aplicação.')


if __name__ == '__main__':
    main()
