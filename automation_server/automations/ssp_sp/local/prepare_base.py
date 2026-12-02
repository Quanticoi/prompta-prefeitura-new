"""Materializa a aplicação autenticada da base SSP, sem modificar a branch atual."""
import hashlib
import json
import secrets
import subprocess
from pathlib import Path

REFERENCE = 'ffbd0358de6a271ae3b437acc268ad539492090f'
LOCAL = Path(__file__).resolve().parent
ROOT = LOCAL.parents[3]
PREFIX = 'automation_server/'
paths = subprocess.check_output([
    'git', 'ls-tree', '-r', '--name-only', REFERENCE, '--',
    PREFIX + 'app.py', PREFIX + 'core', PREFIX + 'templates', PREFIX + 'static',
], cwd=ROOT).decode().splitlines()
manifest = {}
for path in paths:
    data = subprocess.check_output(['git', 'show', f'{REFERENCE}:{path}'], cwd=ROOT)
    relative = path.removeprefix(PREFIX)
    destination = LOCAL / '.base' / relative
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(data)
    manifest[relative] = hashlib.sha256(data).hexdigest()
(LOCAL / '.base' / 'base-manifest.json').write_text(
    json.dumps({'commit': REFERENCE, 'sha256': manifest}, indent=2), encoding='utf-8')

# Banco local criado nesta sessão ainda não tem usuários. Nunca altera uma senha existente.
credentials = LOCAL / '.auth.env'
if not credentials.exists():
    credentials.write_text(
        'BOOTSTRAP_ADMIN_EMAIL=quantico.bi@gmail.com\n'
        + 'BOOTSTRAP_ADMIN_PASSWORD=' + secrets.token_urlsafe(24) + '\n', encoding='utf-8')
print(f'Base autenticada preparada: {len(manifest)} arquivos do commit {REFERENCE}.')
print('Credenciais de primeiro acesso disponíveis em local/.auth.env (não versionado).')
