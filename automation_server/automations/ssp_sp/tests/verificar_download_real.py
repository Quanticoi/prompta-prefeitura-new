"""Mede um download público isolado e valida o PDF; sem importar IA ou SMTP."""
import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from downloads import baixar_pdf, validar_pdf


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('url')
    parser.add_argument('destino', type=Path)
    parser.add_argument('--tentativas', type=int, default=1)
    args = parser.parse_args()
    if args.tentativas < 1:
        parser.error('tentativas deve ser positivo')
    args.destino.parent.mkdir(parents=True, exist_ok=True)
    inicio = time.perf_counter()
    resultado = baixar_pdf(args.url, args.destino, tentativas=args.tentativas)
    prova = {'url': args.url, 'resultado': resultado,
             'segundos': round(time.perf_counter() - inicio, 3),
             'tentativas_maximas': args.tentativas, 'ia': False, 'smtp': False}
    if resultado.startswith('Sucesso:'):
        prova.update(bytes=args.destino.stat().st_size, paginas=validar_pdf(args.destino),
                     sha256=hashlib.sha256(args.destino.read_bytes()).hexdigest())
    args.destino.with_suffix('.json').write_text(
        json.dumps(prova, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(prova, ensure_ascii=False), flush=True)
    return 0 if resultado.startswith('Sucesso:') else 1


if __name__ == '__main__':
    sys.exit(main())
