"""Usa PDFs reais já validados e Gemini real, capturando MIME sem acessar SMTP."""
import json
import hashlib
import os
import sys
import time
import threading
from contextlib import ExitStack
from datetime import datetime
from email import message_from_string
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main():
    import exec_diario_ssp as ssp
    import selecao_editorial as selecao
    from downloads import validar_pdf
    pasta = Path(sys.argv[1]).resolve()
    coleta_local = '--coleta-local' in sys.argv[2:]
    somente_cache = '--somente-cache' in sys.argv[2:]
    sem_cache = '--sem-cache' in sys.argv[2:]
    if somente_cache and sem_cache:
        raise ValueError('Escolha somente-cache ou sem-cache')
    inicio_teste = time.perf_counter()
    tempos = {}
    contadores = {'cache': 0, 'gemini': 0}
    data_teste = datetime.strptime(pasta.name, '%Y%m%d')

    class DataDoTeste(datetime):
        @classmethod
        def now(cls, tz=None):
            return tz.localize(data_teste) if tz is not None else data_teste

    evidencias = json.loads((pasta / 'resultado.json').read_text(encoding='utf-8'))
    arquivos = {p['arquivo']: p for p in evidencias['pdfs']}
    ssp.PASTA_DOWNLOAD = str(pasta)
    ssp.ARQUIVO_SAIDA_CSV = str(pasta / 'intermediario.csv')
    ssp.EMAIL_DESTINATARIOS = ['rui.lima@fsbholding.com.br']

    def arquivo_validado(url, path):
        prova = arquivos[Path(path).name]
        assert prova['url'] == url and prova['bytes'] == Path(path).stat().st_size
        validar_pdf(path)
        return f'Sucesso: {Path(path).name}'

    modelo_real = ssp.genai.GenerativeModel
    analisar_real = ssp.analisar_candidatos
    revisar_real = selecao.revisar_selecao
    extrair_real = ssp.processar_e_concatenar_pdfs

    def medir(nome, funcao, *args):
        inicio = time.perf_counter()
        try:
            return funcao(*args)
        finally:
            tempos[nome] = round(time.perf_counter() - inicio, 3)
            print(f'TEMPO {nome}: {tempos[nome]:.1f}s', flush=True)

    def analisar_com_evidencias(candidatos, template, gerar, config):
        (pasta / 'candidatos.json').write_text(json.dumps(candidatos, ensure_ascii=False, indent=2), encoding='utf-8')
        analises = medir('analise', analisar_real, candidatos, template, gerar, config)
        (pasta / 'analises_preliminares.json').write_text(json.dumps(analises, ensure_ascii=False, indent=2), encoding='utf-8')
        return analises

    def revisar_com_evidencias(candidatos, analises, gerar, config):
        revisadas = medir('revisao_relevancia', revisar_real, candidatos, analises, gerar, config)
        (pasta / 'analises.json').write_text(json.dumps(revisadas, ensure_ascii=False, indent=2), encoding='utf-8')
        return revisadas

    class ModeloComProgresso:
        contador_lock = threading.Lock()
        chamadas = 0

        def __init__(self, nome, **kwargs):
            self.modelo = modelo_real(nome, **kwargs)
            self.config = json.dumps([nome, kwargs], sort_keys=True)

        def generate_content(self, prompt, **kwargs):
            with self.contador_lock:
                type(self).chamadas += 1
                numero = type(self).chamadas
            contrato = json.dumps(kwargs['generation_config'], sort_keys=True) if 'generation_config' in kwargs else ''
            chave = hashlib.sha256((self.config + contrato + prompt).encode()).hexdigest()
            cache = pasta / 'cache-modelo'
            cache.mkdir(exist_ok=True)
            arquivo = cache / (chave + '.json')
            if arquivo.exists() and not sem_cache:
                with self.contador_lock:
                    contadores['cache'] += 1
                print(f'Resposta real já registrada: chamada {numero}', flush=True)
                texto = arquivo.read_text(encoding='utf-8')
                (pasta / f'modelo-{numero}.json').write_text(texto, encoding='utf-8')
                (pasta / f'prompt-{numero}.txt').write_text(prompt, encoding='utf-8')
                return SimpleNamespace(text=texto,
                                       candidates=[SimpleNamespace(finish_reason=1)])
            if somente_cache:
                raise RuntimeError(f'Cache ausente para {chave}; modo offline não chama Gemini')
            with self.contador_lock:
                contadores['gemini'] += 1
            print(f'Gemini real: chamada {numero} ({len(prompt)} caracteres)', flush=True)
            # Preserva a entrada mesmo se a API encerrar por timeout.
            (pasta / f'prompt-{numero}.txt').write_text(prompt, encoding='utf-8')
            resposta = self.modelo.generate_content(prompt, **kwargs)
            (pasta / f'modelo-{numero}.json').write_text(resposta.text, encoding='utf-8')
            if resposta.candidates and resposta.candidates[0].finish_reason == 1:
                arquivo.write_text(resposta.text, encoding='utf-8')
            return resposta

    capturas = []

    def capturar_previa(diretorio, mensagem):
        mime = message_from_string(mensagem)
        assert mime['To'] == 'rui.lima@fsbholding.com.br'
        assert mime['Cc'] is None and mime['Bcc'] is None
        capturas.append(diretorio)
        (pasta / 'preview.eml').write_text(mensagem, encoding='utf-8')
        for parte in mime.get_payload():
            ext = 'html' if parte.get_content_type() == 'text/html' else 'txt'
            (pasta / f'preview.{ext}').write_bytes(parte.get_payload(decode=True))

    with ExitStack() as local, patch.object(ssp, 'datetime', DataDoTeste), \
         patch.object(ssp, 'download_pdf', arquivo_validado), \
         patch.object(ssp, 'processar_e_concatenar_pdfs', lambda paths: medir('extracao', extrair_real, paths)), \
         patch.object(ssp, 'analisar_candidatos', analisar_com_evidencias), \
         patch.object(selecao, 'revisar_selecao', revisar_com_evidencias), \
         patch.object(ssp.genai, 'GenerativeModel', ModeloComProgresso), \
         patch.object(ssp, 'salvar_previa', capturar_previa):
        if coleta_local:
            from fonte_local import preparar_coleta_local
            api, url_edicao = preparar_coleta_local(ssp, pasta)
            local.enter_context(patch.object(ssp, 'consultar_api', api))
            local.enter_context(patch.object(ssp, 'consultar_url_edicao', url_edicao))
            local.enter_context(patch.object(ssp.session, 'get', side_effect=AssertionError('Download/rede DOE proibidos no teste local')))
            print('COLETA LOCAL: PDFs e catálogo preservados; nenhuma consulta ao DOE.', flush=True)
        codigo = ssp.main()
    tempos['total'] = round(time.perf_counter() - inicio_teste, 3)
    metricas = {'segundos': tempos, 'chamadas': contadores, 'coleta_local': coleta_local,
                'smtp': 'simulado', 'exit_code': codigo}
    (pasta / 'tempos.json').write_text(json.dumps(metricas, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(metricas, ensure_ascii=False), flush=True)
    if codigo != 0 or len(capturas) != 1:
        raise RuntimeError(f'Fluxo incompleto: exit={codigo}, mensagens capturadas={len(capturas)}')
    print('TESTE REAL CONCLUÍDO: análise e MIME válidos. SMTP simulado, zero e-mails enviados.', flush=True)


if __name__ == '__main__':
    main()
