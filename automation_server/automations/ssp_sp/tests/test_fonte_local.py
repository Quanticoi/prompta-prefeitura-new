import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from fonte_local import preparar_coleta_local


class FonteLocalTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.pasta = Path(self.temp.name)
        self.ssp = SimpleNamespace(TARGET_SUFFIXES=[f'_Executivo_Secao{i}.pdf' for i in range(4)],
                                   BASE_URL_JOURNALS='https://doe.test/journals',
                                   BASE_URL_SECTIONS='https://doe.test/sections')
        self.manifesto = {'data_edicao': '2026-11-16', 'pdfs': []}
        for i, sufixo in enumerate(self.ssp.TARGET_SUFFIXES):
            nome = '20261116' + sufixo
            dados = f'conteudo preservado {i}'.encode()
            (self.pasta / nome).write_bytes(dados)
            self.manifesto['pdfs'].append({'arquivo': nome, 'bytes': len(dados),
                'sha256': hashlib.sha256(dados).hexdigest(), 'origem': {
                    'journal_id': 'j1', 'section_id': str(i),
                    'caderno': f'Executivo – Secao{i}', 'url_pdf': f'https://doe.test/{i}.pdf'}})
        self.salvar()

    def salvar(self):
        (self.pasta / 'coleta-local.json').write_text(json.dumps(self.manifesto), encoding='utf-8')

    def test_catalogo_preserva_ids_urls_e_impede_outra_edicao(self):
        api, url = preparar_coleta_local(self.ssp, self.pasta)
        journals = api('https://doe.test/journals?date=2026-11-16')['items']
        sections = api('https://doe.test/sections?date=2026-11-16&journalId=j1')['items']
        self.assertEqual(4, len(sections))
        self.assertEqual('https://doe.test/2.pdf', url(journals[0], sections[2], '2026-11-16', True))
        with self.assertRaisesRegex(ValueError, 'Data diferente'):
            api('https://doe.test/journals?date=2026-11-17')
        with self.assertRaises(AssertionError):
            api('https://doe.test/inesperado?date=2026-11-16')

    def test_pdf_alterado_mesmo_tamanho_e_rejeitado(self):
        p = self.pasta / self.manifesto['pdfs'][0]['arquivo']
        p.write_bytes(b'x' * p.stat().st_size)
        with self.assertRaisesRegex(ValueError, 'diverge'):
            preparar_coleta_local(self.ssp, self.pasta)

    def test_caderno_ausente_nao_gera_cobertura_parcial(self):
        self.manifesto['pdfs'].pop()
        self.salvar()
        with self.assertRaisesRegex(ValueError, 'quatro cadernos'):
            preparar_coleta_local(self.ssp, self.pasta)
