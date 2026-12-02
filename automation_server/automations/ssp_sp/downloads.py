"""Downloads completos, cache curto por edição e recuperação dos cadernos pendentes."""
import hashlib
import json
import os
import re
import tempfile
import time
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import requests

from relatorio_ssp import ErroRelatorio, carregar_config, validar_url
from execucao_lotes import progresso

CACHE_SEGUNDOS = 3600


def _edicao_identificada(url):
    partes = urlsplit(url)
    return (partes.hostname == 'do-api-publication-pdf.doe.sp.gov.br'
            and not partes.query and not partes.fragment
            and re.fullmatch(r'/v1/editions/[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}', partes.path))


def _manifesto(destino):
    return destino.with_name(destino.name + '.download.json')


def _cache_valido(destino, url):
    # Reutilização curta do mesmo identificador oficial consultado nesta execução.
    # Não presume que um arquivo arbitrário com o mesmo nome seja da mesma edição.
    if not _edicao_identificada(url):
        return False
    try:
        dados = json.loads(_manifesto(destino).read_text(encoding='utf-8'))
        if (dados['versao'] != 1 or dados['url'] != url
                or not 0 <= time.time() - dados['concluido_em'] < CACHE_SEGUNDOS
                or dados['bytes'] != destino.stat().st_size):
            return False
        with destino.open('rb') as arquivo:
            if hashlib.file_digest(arquivo, 'sha256').hexdigest() != dados['sha256']:
                return False
        validar_pdf(destino)
        return True
    except (OSError, ValueError, KeyError, TypeError):
        return False


def _salvar_cache(destino, url, tamanho, digest):
    if not _edicao_identificada(url):
        return
    dados = {'versao': 1, 'url': url, 'bytes': tamanho, 'sha256': digest,
             'concluido_em': time.time()}
    temporario = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=destino.parent,
                                         prefix=destino.name + '.', suffix='.json.part', delete=False) as arquivo:
            temporario = Path(arquivo.name)
            json.dump(dados, arquivo, ensure_ascii=False)
        os.replace(temporario, _manifesto(destino))
    finally:
        if temporario:
            temporario.unlink(missing_ok=True)


def baixar_colecao(tarefas, baixar, rodadas=3):
    """Cada rodada tenta só os pendentes; nunca entrega uma coleção incompleta."""
    pendentes = list(tarefas)
    concluidos = set()
    for rodada in range(1, rodadas + 1):
        if not pendentes:
            break
        progresso(f'Download: rodada {rodada}/{rodadas}; {len(pendentes)} pendentes, '
                  f'{len(concluidos)} concluídos e preservados.')
        falhas = []
        for url, path in pendentes:
            resultado = baixar(url, path)
            if resultado.startswith('Sucesso:'):
                concluidos.add(path)
            else:
                falhas.append((url, path))
        pendentes = falhas
        if pendentes and rodada < rodadas:
            espera = 30 * rodada
            progresso(f'Download: aguardando {espera}s para recuperar somente '
                      f'{len(pendentes)} cadernos. PDFs concluídos não serão baixados novamente.')
            time.sleep(espera)
    if pendentes:
        nomes = ', '.join(Path(path).name for _, path in pendentes)
        raise ErroRelatorio(f'Download incompleto: {nomes}. {len(concluidos)} PDFs concluídos '
                            'preservados; nova execução reutiliza o cache válido por até 1 hora. '
                            'E-mail não enviado.')
    return [path for _, path in tarefas]


def validar_pdf(path):
    import fitz
    with open(path, 'rb') as arquivo:
        if arquivo.read(5) != b'%PDF-':
            raise ErroRelatorio('Resposta não é um PDF')
        arquivo.seek(max(0, os.path.getsize(path) - 2048))
        if b'%%EOF' not in arquivo.read():
            raise ErroRelatorio('PDF sem marcador de conclusão')
    try:
        with fitz.open(path) as doc:
            if not doc.is_pdf or doc.is_repaired or doc.needs_pass or doc.page_count < 1:
                raise ErroRelatorio('PDF incompleto, reparado ou protegido')
            return doc.page_count
    except ErroRelatorio:
        raise
    except Exception as exc:
        raise ErroRelatorio(f'PDF inválido: {exc}') from exc


def baixar_pdf(download_url, file_path, tentativas=6):
    destino = Path(file_path)
    config = carregar_config()
    try:
        validar_url(download_url, config)
    except ErroRelatorio as exc:
        progresso(f'URL de download inválida: {exc}')
        return f'Falha: {destino.name}'
    if _cache_valido(destino, download_url):
        progresso(f'PDF reutilizado: {destino.name} (URL, tamanho, SHA-256 e integridade conferidos).')
        return f'Sucesso: {destino.name}'
    for tentativa in range(tentativas):
        # Uma conexão nova após falha, sem reaproveitar sessão interrompida.
        with requests.Session() as client:
            client.headers.update({'User-Agent': 'Mozilla/5.0', 'Accept-Encoding': 'identity'})
            response = None
            parcial = None
            inicio = time.monotonic()
            recebido = 0
            try:
                progresso(f'Download {destino.name}: tentativa {tentativa + 1}/{tentativas} iniciada.')
                url = validar_url(download_url, config)
                for _ in range(6):
                    response = client.get(url, stream=True, timeout=(20, 180), allow_redirects=False)
                    if response.status_code not in {301, 302, 303, 307, 308}:
                        break
                    location = response.headers.get('Location')
                    response.close()
                    if not location:
                        raise ErroRelatorio('Redirecionamento sem destino')
                    url = validar_url(urljoin(url, location), config)
                else:
                    raise ErroRelatorio('Excesso de redirecionamentos do PDF')
                response.raise_for_status()
                if response.status_code != 200:
                    raise ErroRelatorio(f'Resposta parcial inesperada: HTTP {response.status_code}')
                tamanho = response.headers.get('Content-Length')
                esperado = int(tamanho) if tamanho is not None else None
                digest = hashlib.sha256()
                ultimo_progresso = time.monotonic()
                # Nunca concatena respostas 200; cada tentativa começa do zero.
                with tempfile.NamedTemporaryFile(mode='wb', dir=destino.parent,
                                                 prefix=destino.name + '.', suffix='.part', delete=False) as arquivo:
                    parcial = Path(arquivo.name)
                    for chunk in response.iter_content(chunk_size=65536):
                        arquivo.write(chunk)
                        recebido += len(chunk)
                        digest.update(chunk)
                        if time.monotonic() - ultimo_progresso >= 15:
                            progresso(f'Download {destino.name}: {recebido}/{esperado or "?"} bytes.')
                            ultimo_progresso = time.monotonic()
                if esperado is not None and recebido != esperado:
                    raise ErroRelatorio(f'Download incompleto: {recebido}/{esperado} bytes')
                paginas = validar_pdf(parcial)
                os.replace(parcial, destino)
                _salvar_cache(destino, download_url, recebido, digest.hexdigest())
                progresso(f'PDF validado: {destino.name} ({recebido} bytes, {paginas} páginas, '
                          f'{time.monotonic() - inicio:.1f}s).')
                return f'Sucesso: {destino.name}'
            except (requests.RequestException, ErroRelatorio, OSError, ValueError) as exc:
                progresso(f'[Tentativa {tentativa + 1}/{tentativas}] Falha ao baixar {destino.name}: '
                          f'{exc}; {recebido} bytes gravados em {time.monotonic() - inicio:.1f}s.')
            finally:
                if response is not None:
                    response.close()
                if parcial:
                    parcial.unlink(missing_ok=True)
        if tentativa + 1 < tentativas:
            time.sleep(min(2 ** (tentativa + 1), 30))
    return f'Falha: {destino.name}'
