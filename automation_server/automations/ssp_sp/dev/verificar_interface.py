"""Disparo explícito e acompanhamento pela rota do botão manual SSP local."""
import argparse
import json
import time
from pathlib import Path
import requests


def ler_env(path):
    return {k: v.strip().strip('\"\'') for k, v in
            (line.split('=', 1) for line in path.read_text(encoding='utf-8-sig').splitlines()
             if '=' in line and not line.lstrip().startswith('#'))}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('registro', type=Path)
    parser.add_argument('--executar', action='store_true')
    parser.add_argument('--acompanhar', action='store_true')
    args = parser.parse_args()
    modulo = Path(__file__).resolve().parents[1]
    env = ler_env(modulo.parents[1] / '.env')
    auth = ler_env(modulo / 'local' / '.auth.env')
    base = env['AUTOMATION_PUBLIC_ORIGIN'].rstrip('/')
    with requests.Session() as client:
        response = client.post(base + '/login', data={
            'email': auth['BOOTSTRAP_ADMIN_EMAIL'],
            'password': auth['BOOTSTRAP_ADMIN_PASSWORD']},
            timeout=15, allow_redirects=False)
        assert response.status_code == 303 and response.headers['Location'] == '/'
        if args.executar:
            if args.registro.exists():
                raise RuntimeError('Registro já existe: acompanhe a execução sem disparar outra.')
            args.registro.parent.mkdir(parents=True, exist_ok=True)
            destinatarios=client.get(base+'/api/recipients/ssp_sp',timeout=15)
            destinatarios.raise_for_status()
            assert {r['email'].lower() for r in destinatarios.json()['recipients']} == {'rui.lima@fsbholding.com.br'}
            # Marca a intenção antes do POST: timeout não autoriza novo envio.
            args.registro.write_text(json.dumps({'status': 'disparo_solicitado'}), encoding='utf-8')
            response = client.post(base + '/runs/execute', data={'job_id': 'ssp_sp'},
                                   headers={'Origin': base}, timeout=30, allow_redirects=False)
            if response.status_code != 303:
                raise RuntimeError(f'Disparo retornou HTTP {response.status_code}; conferir histórico antes de repetir')
            run_id = int(response.headers['Location'].rsplit('/', 1)[1])
            args.registro.write_text(json.dumps({'run_id': run_id, 'url': base + '/runs/' + str(run_id)}), encoding='utf-8')
        registro = json.loads(args.registro.read_text(encoding='utf-8'))
        while True:
            response = client.get(base + '/api/runs/' + str(registro['run_id']), timeout=15)
            response.raise_for_status()
            status = response.json()
            args.registro.with_suffix('.status.json').write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding='utf-8')
            run = status['run']
            print(json.dumps({'url': registro['url'], 'run': run}, ensure_ascii=False), flush=True)
            if run.get('ended_at'):
                print(status.get('log_text', '')[-3500:], flush=True)
                break
            if not args.acompanhar: break
            time.sleep(30)


if __name__ == '__main__':
    main()
