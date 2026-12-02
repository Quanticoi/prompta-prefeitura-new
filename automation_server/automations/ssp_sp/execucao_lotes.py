"""Lotes SSP independentes, com concorrência limitada e ordem final estável."""
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
import logging
from pathlib import Path


_log = logging.getLogger('ssp.progresso')
_log.propagate = False


def iniciar_progresso(caminho):
    encerrar_progresso()
    handler = logging.FileHandler(Path(caminho), mode='w', encoding='utf-8')
    handler.setFormatter(logging.Formatter('%(asctime)s %(message)s'))
    _log.addHandler(handler)
    _log.setLevel(logging.INFO)


def encerrar_progresso():
    for handler in list(_log.handlers):
        _log.removeHandler(handler)
        handler.close()


def progresso(mensagem):
    print(mensagem, flush=True)
    _log.info(mensagem)


def executar_lotes(lotes, processar, config, etapa):
    trabalhadores = config.get('chamadas_simultaneas', 1)
    if type(trabalhadores) is not int or not 1 <= trabalhadores <= 8:
        raise ValueError('chamadas_simultaneas deve ser inteiro entre 1 e 8')
    if not lotes:
        return []
    progresso(f'{etapa}: {len(lotes)} lotes, até {trabalhadores} chamadas simultâneas.')
    resultados = [None] * len(lotes)
    pendentes = iter(enumerate(lotes))
    concluidos = 0
    # Somente a janela ativa é submetida. Uma falha impede novos lotes.
    with ThreadPoolExecutor(max_workers=trabalhadores) as executor:
        ativos = {}

        def submeter():
            item = next(pendentes, None)
            if item is not None:
                indice, lote = item
                ativos[executor.submit(processar, lote)] = indice

        for _ in range(min(trabalhadores, len(lotes))):
            submeter()
        while ativos:
            prontos, _ = wait(ativos, return_when=FIRST_COMPLETED)
            # Verifica todas as falhas desta rodada antes de abrir a próxima.
            aprovados = [(future, future.result()) for future in prontos]
            for future, resultado in aprovados:
                indice = ativos.pop(future)
                resultados[indice] = resultado
                concluidos += 1
                progresso(f'{etapa}: {concluidos}/{len(lotes)} lotes validados '
                          f'(lote {indice + 1}, {len(lotes[indice])} itens).')
            for _ in aprovados:
                submeter()
    return resultados
