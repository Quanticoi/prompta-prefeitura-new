import sys
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import requests
import downloads


class DownloadTests(unittest.TestCase):
    def setUp(self):
        import fitz
        with fitz.open() as doc:
            doc.new_page()
            self.pdf = doc.tobytes()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'edicao.pdf'
        self.url = 'https://doe.sp.gov.br/edicao.pdf'
        self.client = MagicMock()
        session = patch.object(downloads.requests, 'Session')
        self.addCleanup(session.stop)
        self.session = session.start()
        self.session.return_value.__enter__.return_value = self.client
        sleep = patch.object(downloads.time, 'sleep')
        self.addCleanup(sleep.stop)
        sleep.start()

    def response(self, body=None, status=200, headers=None):
        body = self.pdf if body is None else body
        response = MagicMock(status_code=status, headers=headers or {'Content-Length': str(len(body))})
        response.iter_content.return_value = iter([body])
        return response

    def test_complete_pdf_published_atomically(self):
        response = self.response()
        self.client.get.return_value = response
        self.assertTrue(downloads.baixar_pdf(self.url, self.path).startswith('Sucesso'))
        self.assertEqual(self.path.read_bytes(), self.pdf)
        response.close.assert_called()
        self.assertFalse(self.path.with_suffix('.pdf.part').exists())

    def test_interrupted_download_restarts_without_appending(self):
        def interrupted(chunk_size):
            yield self.pdf[:100]
            raise requests.exceptions.ChunkedEncodingError('IncompleteRead')
        first = self.response()
        first.iter_content.side_effect = interrupted
        self.client.get.side_effect = [first, self.response()]
        self.assertTrue(downloads.baixar_pdf(self.url, self.path, 2).startswith('Sucesso'))
        self.assertEqual(self.path.read_bytes(), self.pdf)
        self.assertEqual(self.client.get.call_count, 2)
        self.assertEqual(self.session.call_count, 2)
        first.close.assert_called()
        self.assertNotIn('Range', str(self.client.get.call_args_list))
        self.assertEqual([], list(self.path.parent.glob('*.part')))

    def preparar_cache(self):
        self.url = 'https://do-api-publication-pdf.doe.sp.gov.br/v1/editions/11600412-2417-442a-ad05-acc0c1d4e7e8'
        self.client.get.return_value = self.response()
        self.assertTrue(downloads.baixar_pdf(self.url, self.path, 1).startswith('Sucesso:'))
        self.client.get.reset_mock()

    def test_nova_execucao_reutiliza_pdf_validado_sem_rede(self):
        self.preparar_cache()
        self.client.get.side_effect = AssertionError('PDF completo não deve ser baixado de novo')
        self.assertTrue(downloads.baixar_pdf(self.url, self.path, 1).startswith('Sucesso:'))
        self.client.get.assert_not_called()
        self.assertEqual(self.pdf, self.path.read_bytes())

    def test_cache_corrompido_nao_e_usado_mesmo_com_tamanho_igual(self):
        self.preparar_cache()
        self.path.write_bytes(b'X' + self.pdf[1:])
        self.client.get.return_value = self.response()
        self.assertTrue(downloads.baixar_pdf(self.url, self.path, 1).startswith('Sucesso:'))
        self.client.get.assert_called_once()
        self.assertEqual(self.pdf, self.path.read_bytes())

    def test_cache_vencido_futuro_ou_sem_proveniencia_exige_download(self):
        self.preparar_cache()
        manifesto = downloads._manifesto(self.path)
        dados = json.loads(manifesto.read_text())
        for alterado in (dados | {'concluido_em': 0},
                         dados | {'concluido_em': downloads.time.time() + 60},
                         dados | {'url': 'https://doe.sp.gov.br/outra-edicao.pdf'},
                         {}, []):
            with self.subTest(alterado=alterado):
                manifesto.write_text(json.dumps(alterado))
                self.client.get.reset_mock()
                self.client.get.return_value = self.response()
                self.assertTrue(downloads.baixar_pdf(self.url, self.path, 1).startswith('Sucesso:'))
                self.client.get.assert_called_once()

    def test_pdf_antigo_sem_manifesto_nao_disfarca_falha(self):
        self.path.write_bytes(self.pdf)
        self.url = 'https://do-api-publication-pdf.doe.sp.gov.br/v1/editions/11600412-2417-442a-ad05-acc0c1d4e7e8'
        self.client.get.side_effect = requests.exceptions.ReadTimeout('indisponível')
        self.assertTrue(downloads.baixar_pdf(self.url, self.path, 1).startswith('Falha:'))

    def test_colecao_recupera_so_pendente_e_preserva_ordem(self):
        tarefas = [('url-a', 'a.pdf'), ('url-b', 'b.pdf'), ('url-c', 'c.pdf')]
        chamadas = []
        def baixar(url, path):
            chamadas.append(path)
            return 'Falha: b' if path == 'b.pdf' and chamadas.count(path) == 1 else 'Sucesso: ' + path
        self.assertEqual(['a.pdf', 'b.pdf', 'c.pdf'], downloads.baixar_colecao(tarefas, baixar))
        self.assertEqual(['a.pdf', 'b.pdf', 'c.pdf', 'b.pdf'], chamadas)

    def test_colecao_incompleta_falha_com_nome_do_caderno(self):
        baixar = MagicMock(side_effect=lambda url, path: 'Sucesso: a' if path == 'a.pdf' else 'Falha: b')
        with self.assertRaisesRegex(downloads.ErroRelatorio, 'b.pdf.*1 PDFs concluídos'):
            downloads.baixar_colecao([('a', 'a.pdf'), ('b', 'b.pdf')], baixar)
        self.assertEqual(4, baixar.call_count)

    def test_wrong_content_length_blocks_publication(self):
        self.client.get.return_value = self.response(headers={'Content-Length': str(len(self.pdf) + 1)})
        self.assertTrue(downloads.baixar_pdf(self.url, self.path, 1).startswith('Falha'))
        self.assertFalse(self.path.exists())

    def test_truncated_pdf_blocks_publication(self):
        self.client.get.return_value = self.response(body=self.pdf[:-30])
        self.assertTrue(downloads.baixar_pdf(self.url, self.path, 1).startswith('Falha'))
        self.assertFalse(self.path.exists())

    def test_html_response_blocks_publication(self):
        self.client.get.return_value = self.response(body=b'<html>server error</html>')
        self.assertTrue(downloads.baixar_pdf(self.url, self.path, 1).startswith('Falha'))
        self.assertFalse(self.path.exists())

    def test_unexpected_partial_response_rejected(self):
        self.client.get.return_value = self.response(status=206)
        self.assertTrue(downloads.baixar_pdf(self.url, self.path, 1).startswith('Falha'))

    def test_failed_retry_keeps_previous_complete_file(self):
        self.path.write_bytes(self.pdf)
        self.client.get.side_effect = requests.exceptions.ReadTimeout('timeout')
        self.assertTrue(downloads.baixar_pdf(self.url, self.path, 2).startswith('Falha'))
        self.assertEqual(self.path.read_bytes(), self.pdf)
        self.assertFalse(self.path.with_suffix('.pdf.part').exists())

    def test_redirect_to_untrusted_host_blocked(self):
        response = self.response(status=302, headers={'Location': 'https://example.invalid/other.pdf'})
        self.client.get.return_value = response
        self.assertTrue(downloads.baixar_pdf(self.url, self.path, 1).startswith('Falha'))
        self.assertEqual(self.client.get.call_count, 1)
        response.close.assert_called()


if __name__ == '__main__':
    unittest.main()
