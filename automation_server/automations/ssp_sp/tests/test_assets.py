"""Regressão do CSS antigo em cache após restauração do login."""
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
HAS_JINJA = importlib.util.find_spec('jinja2') is not None
if HAS_JINJA:
    from jinja2 import DictLoader, Environment
    from local.assets import VersionedStylesheetLoader


@unittest.skipUnless(HAS_JINJA, 'Requer Jinja2 do ambiente da aplicação')
class AssetTests(unittest.TestCase):
    def test_login_e_painel_recebem_a_mesma_versao_real_do_css(self):
        with tempfile.TemporaryDirectory() as directory:
            css = Path(directory) / 'style.css'
            css.write_text('.login-shell {display:grid}', encoding='utf-8')
            original = DictLoader({
                'login.html': '<link href="/static/style.css" rel="stylesheet">',
                'base.html': '<link href="/static/style.css?v=antigo" rel="stylesheet">',
            })
            first = VersionedStylesheetLoader(original, css)
            env = Environment(loader=first)
            expected = f'/static/style.css?v={first.version}'
            for name in ('login.html', 'base.html'):
                self.assertIn(expected, env.get_template(name).render())
            self.assertNotIn('?v=', original.mapping['login.html'])
            css.write_text('.login-shell {display:flex}', encoding='utf-8')
            second = VersionedStylesheetLoader(original, css)
            self.assertNotEqual(first.version, second.version)


if __name__ == '__main__':
    unittest.main()
