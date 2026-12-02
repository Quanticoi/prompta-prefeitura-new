"""Sonda HTTP/HTTPS de um caderno; não chama modelo nem envia e-mail."""
import sys
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main():
    import exec_diario_ssp as ssp
    data = sys.argv[1]
    journals = ssp.consultar_api(f'{ssp.BASE_URL_JOURNALS}?date={data}')['items']
    journal = next(j for j in journals if j['name'] == 'Executivo')
    sections = ssp.consultar_api(f"{ssp.BASE_URL_SECTIONS}?journalId={journal['id']}&date={data}")['items']
    nome_secao = sys.argv[2] if len(sys.argv) > 2 else 'Atos de Pessoal'
    section = next(s for s in sections if s['name'] == nome_secao)
    url = ssp.consultar_url_edicao(journal, section, data, True)
    print('URL retornada:', url, flush=True)
    for scheme, offset in [('http', None), ('https', None), ('https', 1048576)]:
        parsed = urlsplit(url)
        target = urlunsplit(parsed._replace(scheme=scheme))
        headers = {'Accept-Encoding': 'identity'}
        if offset is not None:
            headers['Range'] = f'bytes={offset}-{offset + 65535}'
        with ssp.session.get(target, headers=headers, stream=True, timeout=(15, 30)) as response:
            print('Resposta:', response.status_code, 'URL final:', response.url, 'Range:', headers.get('Range'), flush=True)
            print({k: v for k, v in response.headers.items() if k.lower() in
                   {'content-length', 'content-range', 'accept-ranges', 'etag', 'last-modified', 'content-type', 'content-encoding', 'server'}}, flush=True)
            chunk = next(response.iter_content(65536))
            print('Primeiro bloco:', len(chunk), 'PDF header:', chunk.startswith(b'%PDF-'), flush=True)


if __name__ == '__main__':
    main()
