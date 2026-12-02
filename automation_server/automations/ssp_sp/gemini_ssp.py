"""Requisições extensas ao mesmo Gemini, com orçamento de raciocínio explícito.

O SDK 0.8.5 instalado não expõe thinkingConfig. Usa a API REST oficial somente
para entradas extensas, sem trocar modelo, provedor, contrato ou validadores.
"""
import re
from types import SimpleNamespace
import requests

LIMITE_ENTRADA_EXTENSA = 90000
ORCAMENTO_RACIOCINIO = 1024


class SaidaTruncada(ValueError):
    """O Gemini esgotou o orçamento de saída antes de concluir o JSON."""


def gerar_extenso(modelo, chave, prompt, esquema, *, timeout=180):
    if not re.fullmatch(r'gemini-[A-Za-z0-9.-]+', modelo):
        raise ValueError('Nome de modelo Gemini inválido')
    config = {'responseMimeType': 'application/json', 'temperature': 0, 'maxOutputTokens': 32768,
              'thinkingConfig': {'thinkingBudget': ORCAMENTO_RACIOCINIO}}
    if esquema is not None:
        # O SDK recebe nomes protobuf; REST usa os nomes JSON correspondentes.
        config['responseSchema'] = {
            {'min_items': 'minItems', 'max_items': 'maxItems'}.get(k, k): v
            for k, v in esquema.items()}
    with requests.Session() as client:
        resposta = client.post(
            f'https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent',
            headers={'x-goog-api-key': chave},
            json={'contents': [{'role': 'user', 'parts': [{'text': prompt}]}],
                  'generationConfig': config},
            timeout=(20, timeout), allow_redirects=False)
        resposta.raise_for_status()
        if resposta.status_code != 200:
            raise ValueError('Resposta HTTP inesperada do Gemini')
        dados = resposta.json()
    candidatos = dados.get('candidates', [])
    if len(candidatos) != 1 or candidatos[0].get('finishReason') != 'STOP':
        motivo = candidatos[0].get('finishReason', 'ausente') if candidatos else 'sem_candidato'
        tipo = SaidaTruncada if len(candidatos) == 1 and motivo == 'MAX_TOKENS' else ValueError
        erro = tipo(f'Resposta extensa do modelo interrompida ou bloqueada: {motivo}; '
                          f'uso={dados.get("usageMetadata", {})}')
        erro.resposta_modelo = dados
        raise erro
    partes = candidatos[0].get('content', {}).get('parts', [])
    texto = ''.join(p['text'] for p in partes if not p.get('thought') and isinstance(p.get('text'), str))
    if not texto.strip():
        raise ValueError('Resposta extensa do modelo vazia')
    return SimpleNamespace(text=texto, candidates=[SimpleNamespace(finish_reason=1)])
