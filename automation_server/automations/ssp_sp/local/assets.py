"""Mantém HTML e CSS da mesma versão na instância local, inclusive após rebuild."""
import hashlib
import re
from pathlib import Path

from jinja2 import BaseLoader


class VersionedStylesheetLoader(BaseLoader):
    def __init__(self, loader, stylesheet: Path):
        self.loader = loader
        self.version = hashlib.sha256(stylesheet.read_bytes()).hexdigest()[:16]

    def get_source(self, environment, template):
        source, filename, uptodate = self.loader.get_source(environment, template)
        source = re.sub(
            r'(?P<prefix>href=["\'])/static/style\.css(?:\?[^"\']*)?(?P<quote>["\'])',
            lambda match: f'{match["prefix"]}/static/style.css?v={self.version}{match["quote"]}',
            source,
        )
        return source, filename, uptodate


def configure_assets(app, templates, stylesheet: Path):
    templates.env.loader = VersionedStylesheetLoader(templates.env.loader, stylesheet)
    templates.env.cache.clear()

    @app.middleware('http')
    async def revalidate_assets(request, call_next):
        response = await call_next(request)
        if request.url.path == '/static/style.css':
            response.headers['Cache-Control'] = 'no-cache'
        elif 'text/html' in response.headers.get('content-type', ''):
            response.headers['Cache-Control'] = 'no-store'
        return response
