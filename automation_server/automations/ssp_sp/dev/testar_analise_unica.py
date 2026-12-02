"""Exercita a avaliação única com fontes reais; produz prévia, sem SMTP."""
import argparse
import json
import sys
import time
import threading
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('corpus', type=Path)
    parser.add_argument('destino', type=Path)
    args = parser.parse_args()
    args.destino.mkdir(parents=True, exist_ok=False)
    import exec_diario_ssp as ssp
    import analise_unica as unica
    import relatorio_ssp as r
    ssp.genai.configure(api_key=ssp.GEMINI_API_KEY)
    modelo = ssp.genai.GenerativeModel(ssp.MODELO_GEMINI)
    candidatos = json.loads((args.corpus / 'candidatos.json').read_text(encoding='utf-8'))
    chamadas, contagens = [], []
    lock = threading.Lock()

    def contar(prompt):
        print(f'Contando tokens de {len(prompt)} caracteres...', flush=True)
        tokens = modelo.count_tokens(prompt).total_tokens
        contagens.append({'caracteres': len(prompt), 'tokens': tokens})
        print(f'Contexto completo: {tokens} tokens.', flush=True)
        return tokens

    def gerar(prompt, esquema):
        with lock:
            n = len(chamadas) + 1
            chamada = {'numero': n, 'caracteres': len(prompt)}
            chamadas.append(chamada)
        (args.destino / f'prompt-{n}.txt').write_text(prompt, encoding='utf-8')
        (args.destino / f'esquema-{n}.json').write_text(json.dumps(esquema, ensure_ascii=False), encoding='utf-8')
        inicio = time.perf_counter()
        print(f'Geração única {n}: {len(prompt)} caracteres.', flush=True)
        try:
            resposta = ssp.gerar_extenso(ssp.MODELO_GEMINI, ssp.GEMINI_API_KEY, prompt, esquema, timeout=180)
        except Exception as exc:
            if hasattr(exc, 'resposta_modelo'):
                (args.destino / f'falha-{n}.json').write_text(json.dumps(exc.resposta_modelo, ensure_ascii=False), encoding='utf-8')
            raise
        chamada['segundos'] = time.perf_counter() - inicio
        (args.destino / f'resposta-{n}.json').write_text(resposta.text, encoding='utf-8')
        print(f'Resposta {n}: {chamada["segundos"]:.1f}s.', flush=True)
        return resposta.text

    inicio = time.perf_counter()
    estado = {'status': 'iniciado', 'candidatos': len(candidatos), 'smtp': False}
    try:
        config = r.carregar_config()
        analises = unica.analisar(candidatos, gerar, contar, config)
        boletim = r.montar_boletim(candidatos, analises, candidatos[0]['data_edicao'], config)
        texto, html = r.renderizar(boletim, config)
        for nome, valor in [('analises', analises), ('boletim', boletim)]:
            (args.destino / (nome + '.json')).write_text(json.dumps(valor, ensure_ascii=False, indent=2), encoding='utf-8')
        (args.destino / 'preview.txt').write_text(texto, encoding='utf-8')
        (args.destino / 'preview.html').write_text(html, encoding='utf-8')
        estado.update(status='sucesso', incluidos=sum(a['incluir'] for a in analises),
                      bullets=sum(len(s) for s in boletim['secoes'].values()))
    except Exception as exc:
        estado.update(status='falha', erro=str(exc))
        raise
    finally:
        estado.update(segundos=time.perf_counter()-inicio, chamadas=chamadas, contagens=contagens)
        (args.destino / 'resultado.json').write_text(json.dumps(estado, ensure_ascii=False, indent=2), encoding='utf-8')
        print(json.dumps(estado, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
