"""Verifica autenticação na instância local sem executar automações ou e-mails."""
from pathlib import Path
import requests

environment = dict(line.split('=', 1) for line in
                   (Path(__file__).resolve().parents[3] / '.env').read_text(encoding='utf-8-sig').splitlines()
                   if '=' in line and not line.lstrip().startswith('#'))
base = environment['AUTOMATION_PUBLIC_ORIGIN'].strip().strip('"\'').rstrip('/')
credentials = dict(line.split('=', 1) for line in Path(__file__).with_name('.auth.env')
                   .read_text(encoding='utf-8').splitlines() if '=' in line)
with requests.Session() as client:
    for path in ('/', '/runs', '/recipients', '/admin/users'):
        response = client.get(base + path, timeout=10, allow_redirects=False)
        assert response.status_code == 303 and response.headers['Location'] == '/login', path
    response = client.get(base + '/api/recipients/ssp_sp', timeout=10)
    assert response.status_code == 401
    page = client.get(base + '/login', timeout=10)
    assert page.status_code == 200 and 'name="password"' in page.text and 'name="email"' in page.text
    print('Sem sessão: painel protegido, API 401 e tela de login disponível.')

    response = client.post(base + '/login', data={
        'email': credentials['BOOTSTRAP_ADMIN_EMAIL'], 'password': 'senha-incorreta-de-teste'},
        timeout=10, allow_redirects=False)
    assert response.status_code == 303 and response.headers['Location'] == '/login?error=1'

    response = client.post(base + '/login', data={
        'email': credentials['BOOTSTRAP_ADMIN_EMAIL'], 'password': credentials['BOOTSTRAP_ADMIN_PASSWORD']},
        timeout=10, allow_redirects=False)
    assert response.status_code == 303 and response.headers['Location'] == '/'
    assert client.cookies.get('automation_session')
    for path in ('/', '/runs', '/recipients?job_id=ssp_sp', '/admin/users'):
        response = client.get(base + path, timeout=10)
        assert response.status_code == 200, path
        if path == '/runs':
            assert 'value="ssp_sp"' in response.text
    print('Senha inválida recusada; login válido, administração e SSP disponíveis.')

    response = client.post(base + '/logout', headers={'Origin': 'https://origem-invalida.example'},
                           timeout=10, allow_redirects=False)
    assert response.status_code == 403
    response = client.post(base + '/logout', headers={'Origin': base}, timeout=10, allow_redirects=False)
    assert response.status_code == 303
    response = client.get(base + '/', timeout=10, allow_redirects=False)
    assert response.status_code == 303 and response.headers['Location'] == '/login'
    print('Proteção de origem e logout verificados. Nenhuma automação disparada.')
