"""Baixa e extrai todos os cadernos reais; não chama IA nem SMTP."""
import json
import sys
import time
import hashlib
import requests
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from contextlib import ExitStack
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main():
    import exec_diario_ssp as ssp
    from downloads import validar_pdf, baixar_colecao
    data = datetime.strptime(sys.argv[1], '%Y-%m-%d')
    pasta = Path(sys.argv[2])
    pasta.mkdir(parents=True, exist_ok=True)
    alvos = {data.strftime('%Y%m%d') + s for s in ssp.TARGET_SUFFIXES}
    paths = []
    resultados = []
    tarefas = []
    inicio = time.perf_counter()
    falhas_simuladas = 0
    with ExitStack() as pilha:
        pilha.enter_context(patch('smtplib.SMTP', side_effect=AssertionError('SMTP proibido neste teste')))
        pilha.enter_context(patch('smtplib.SMTP_SSL', side_effect=AssertionError('SMTP proibido neste teste')))
        journals = ssp.consultar_api(f'{ssp.BASE_URL_JOURNALS}?date={data:%Y-%m-%d}')['items']
        for journal in journals:
            sections = ssp.consultar_api(f"{ssp.BASE_URL_SECTIONS}?journalId={journal['id']}&date={data:%Y-%m-%d}")['items']
            for section in sections:
                nome = f"{data:%Y%m%d}_{ssp.sanitize_filename(journal['name'])}_{ssp.sanitize_filename(section['name'])}.pdf"
                url = ssp.consultar_url_edicao(journal, section, data.strftime('%Y-%m-%d'), nome in alvos)
                if not url:
                    continue
                tarefas.append((url, str(pasta / nome)))
                if nome in alvos:
                    paths.append(str(pasta / nome))
        if {Path(p).name for p in paths} != alvos:
            raise RuntimeError('Quatro cadernos SSP obrigatórios não encontrados')

        if '--simular-queda' in sys.argv[3:]:
            alvo_url = next(url for url, path in tarefas if path.endswith('_Executivo_Atos de Gestão e Despesas.pdf'))
            get_real = requests.Session.get
            def get_com_queda(client, url, **kwargs):
                nonlocal falhas_simuladas
                resposta = get_real(client, url, **kwargs)
                if (urlsplit(url).path == urlsplit(alvo_url).path and resposta.status_code == 200
                        and falhas_simuladas < 2):
                    iter_real = resposta.iter_content
                    def interromper(chunk_size):
                        nonlocal falhas_simuladas
                        yield next(iter_real(chunk_size))
                        falhas_simuladas += 1
                        raise requests.exceptions.ChunkedEncodingError('QUEDA SIMULADA após primeiro bloco real')
                    resposta.iter_content = interromper
                return resposta
            pilha.enter_context(patch.object(requests.Session, 'get', get_com_queda))

        def baixar(url, path):
            if '--reutilizar' in sys.argv[3:] and Path(path).exists():
                validar_pdf(path)
                return 'Sucesso: arquivo preservado para teste'
            return ssp.download_pdf(url, path)

        baixar_colecao(tarefas, baixar)
        segundos_download = round(time.perf_counter() - inicio, 3)
        if '--simular-queda' in sys.argv[3:] and falhas_simuladas != 2:
            raise RuntimeError('Teste de recuperação exige duas quedas; use uma pasta nova sem cache')
        for url, path in tarefas:
            arquivo = Path(path)
            resultados.append({'arquivo': arquivo.name, 'bytes': arquivo.stat().st_size, 'url': url,
                               'paginas': validar_pdf(path),
                               'sha256': hashlib.sha256(arquivo.read_bytes()).hexdigest()})

        segundos_cache = None
        if '--testar-cache' in sys.argv[3:]:
            inicio_cache = time.perf_counter()
            with patch.object(requests.Session, 'get', side_effect=AssertionError('Cache completo não deve usar rede')):
                baixar_colecao(tarefas, ssp.download_pdf)
            segundos_cache = round(time.perf_counter() - inicio_cache, 3)
            print(f'RECUPERAÇÃO OFFLINE: todos os PDFs reutilizados em {segundos_cache}s; zero rede.', flush=True)
        frame = ssp.processar_e_concatenar_pdfs(sorted(paths))
        frame.to_csv(pasta / 'extracao.csv', index=False)
        print(f'Extração real: {len(frame)} publicações, {len(frame.attrs["origens"])} origens.', flush=True)
        (pasta / 'resultado.json').write_text(json.dumps({
            'pdfs': resultados, 'publicacoes': len(frame), 'email_enviado': False,
            'falhas_simuladas': falhas_simuladas, 'segundos_download': segundos_download,
            'segundos_cache_sem_rede': segundos_cache, 'segundos_total': round(time.perf_counter() - inicio, 3),
        }, ensure_ascii=False, indent=2), encoding='utf-8')
        print('TESTE REAL CONCLUÍDO. Nenhuma chamada a IA ou SMTP.', flush=True)


if __name__ == '__main__':
    main()
