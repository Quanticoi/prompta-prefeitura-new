"""Analisa apenas um candidato preservado, com Gemini real e sem SMTP."""
import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('prefixo_id')
    parser.add_argument('--edicao', default='20261116')
    parser.add_argument('--corpus', type=Path)
    parser.add_argument('--reusar-segmentos', action='store_true',
                        help='Reutiliza apenas segmentações idênticas; análise/revisão sempre novas')
    parser.add_argument('--limitar-raciocinio', action='store_true',
                        help='Exercita a recuperação REST com orçamento limitado em todas as chamadas')
    parser.add_argument('--revisar-analise', type=Path,
                        help='Valida uma análise preliminar preservada e exercita somente a revisão')
    args = parser.parse_args()
    pasta = args.corpus or Path(__file__).parent / 'edicoes' / args.edicao
    candidatos = json.loads((pasta / 'candidatos.json').read_text(encoding='utf-8'))
    candidatos = [c for c in candidatos if c['id'].startswith(args.prefixo_id)]
    if len(candidatos) != 1:
        raise ValueError('Prefixo precisa identificar exatamente um candidato')
    import exec_diario_ssp as ssp
    import relatorio_ssp as r
    ssp.genai.configure(api_key=ssp.GEMINI_API_KEY)
    parametros = {'generation_config': {'response_mime_type': 'application/json'}}
    modelo = ssp.genai.GenerativeModel(ssp.MODELO_GEMINI, **parametros)
    config_modelo = json.dumps([ssp.MODELO_GEMINI, parametros], sort_keys=True)
    cache = pasta / 'cache-modelo'
    cache.mkdir(exist_ok=True)
    chamadas = 0

    def gerar(prompt, esquema=None):
        nonlocal chamadas
        chamadas += 1
        contrato = {'response_schema': esquema, 'temperature': 0}
        extensa = args.limitar_raciocinio or len(prompt) > ssp.LIMITE_ENTRADA_EXTENSA
        if extensa:
            contrato['thinking_config'] = {'thinking_budget': ssp.ORCAMENTO_RACIOCINIO}
        chave = hashlib.sha256((config_modelo + json.dumps(contrato, sort_keys=True) + prompt).encode()).hexdigest()
        if (args.reusar_segmentos and esquema and esquema.get('type') == 'OBJECT'
                and 'faixas' in esquema.get('properties', {}) and (cache / (chave + '.json')).exists()):
            print('Segmentação idêntica reaproveitada; análise/revisão continuam novas.', flush=True)
            return (cache / (chave + '.json')).read_text(encoding='utf-8')
        print(f'Caso isolado: chamada NOVA {chamadas}; {len(prompt)} caracteres.', flush=True)
        inicio_chamada = time.perf_counter()
        resposta = (ssp.gerar_extenso(ssp.MODELO_GEMINI, ssp.GEMINI_API_KEY, prompt, esquema)
                    if extensa else modelo.generate_content(prompt, generation_config=contrato,
                                           request_options={'timeout': 180, 'retry': None}))
        if not resposta.candidates or resposta.candidates[0].finish_reason != 1:
            raise r.ErroRelatorio('Resposta interrompida')
        print(f'Resposta recebida em {time.perf_counter() - inicio_chamada:.1f}s.', flush=True)
        (cache / (chave + '.json')).write_text(resposta.text, encoding='utf-8')
        return resposta.text

    inicio = time.perf_counter()
    config = r.carregar_config()
    if args.revisar_analise:
        analises = r.validar_resposta(args.revisar_analise.read_text(encoding='utf-8'), candidatos, config)
    else:
        analises = r.analisar_candidatos(candidatos, (RAIZ / 'prompt_ssp.txt').read_text(encoding='utf-8-sig'), gerar, config)
    from selecao_editorial import revisar_selecao
    analises = revisar_selecao(candidatos, analises, gerar, config)
    boletim = r.montar_boletim(candidatos, analises, candidatos[0]['data_edicao'], config)
    texto, html = r.renderizar(boletim, config)
    destino = pasta / 'casos' / candidatos[0]['id'][:12]
    destino.mkdir(parents=True, exist_ok=True)
    (destino / 'analise.json').write_text(json.dumps(analises, ensure_ascii=False, indent=2), encoding='utf-8')
    (destino / 'preview.txt').write_text(texto, encoding='utf-8')
    (destino / 'preview.html').write_text(html, encoding='utf-8')
    print(f'Caso validado em {time.perf_counter() - inicio:.1f}s; {chamadas} chamadas; nenhum SMTP.', flush=True)


if __name__ == '__main__':
    main()
