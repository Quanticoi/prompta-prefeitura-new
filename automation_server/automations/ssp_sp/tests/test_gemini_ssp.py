import unittest
from unittest.mock import MagicMock, patch

import requests
from gemini_ssp import SaidaTruncada, gerar_extenso


class GeminiExtensoTests(unittest.TestCase):
    def resposta(self, dados, status=200):
        sessao = MagicMock()
        resposta = sessao.__enter__.return_value.post.return_value
        resposta.status_code = status
        resposta.json.return_value = dados
        return sessao, resposta

    def test_contrato_completo_e_texto_sem_raciocinio(self):
        sessao, _ = self.resposta({'candidates': [{'finishReason': 'STOP', 'content': {
            'parts': [{'text': 'interno', 'thought': True}, {'text': '{'}, {'text': '}'}]}}]})
        esquema = {'type': 'OBJECT', 'properties': {'nome': {'type': 'STRING'}}}
        prompt = 'fonte literal ' * 10000
        with patch('gemini_ssp.requests.Session', return_value=sessao):
            resultado = gerar_extenso('gemini-2.5-flash', 'chave-teste', prompt, esquema)
        chamada = sessao.__enter__.return_value.post.call_args
        self.assertNotIn('chave-teste', chamada.args[0])
        self.assertEqual(chamada.kwargs['headers'], {'x-goog-api-key': 'chave-teste'})
        self.assertEqual(chamada.kwargs['json']['contents'][0]['parts'][0]['text'], prompt)
        config = chamada.kwargs['json']['generationConfig']
        self.assertEqual(config['responseSchema'], esquema)
        self.assertEqual(config['thinkingConfig'], {'thinkingBudget': 1024})
        self.assertEqual(chamada.kwargs['timeout'], (20, 180))
        self.assertFalse(chamada.kwargs['allow_redirects'])
        self.assertEqual(resultado.text, '{}')
        self.assertEqual(resultado.candidates[0].finish_reason, 1)

    def test_respostas_incompletas_bloqueadas_ou_vazias_falham(self):
        for dados in [{}, {'candidates': []},
                      {'candidates': [{'finishReason': 'MAX_TOKENS'}]},
                      {'candidates': [{'finishReason': 'STOP'}]},
                      {'candidates': [{'finishReason': 'STOP', 'content': {
                          'parts': [{'thought': True, 'text': 'interno'}]}}]}]:
            with self.subTest(dados=dados):
                sessao, _ = self.resposta(dados)
                with patch('gemini_ssp.requests.Session', return_value=sessao):
                    with self.assertRaises(ValueError) as erro:
                        gerar_extenso('gemini-2.5-flash', 'chave-teste', 'fonte', None)
                    truncada = dados.get('candidates') == [{'finishReason': 'MAX_TOKENS'}]
                    self.assertEqual(isinstance(erro.exception, SaidaTruncada), truncada)

    def test_cardinalidade_sdk_convertida_para_rest_sem_mutacao(self):
        esquema = {'type': 'ARRAY', 'min_items': 1, 'max_items': 1,
                   'items': {'type': 'STRING'}}
        sessao, _ = self.resposta({'candidates': [{'finishReason': 'STOP',
            'content': {'parts': [{'text': '["ok"]'}]}}]})
        with patch('gemini_ssp.requests.Session', return_value=sessao):
            gerar_extenso('gemini-2.5-flash', 'chave-teste', 'fonte', esquema)
        enviado = sessao.__enter__.return_value.post.call_args.kwargs['json']['generationConfig']['responseSchema']
        self.assertEqual(1, enviado['minItems'])
        self.assertEqual(1, enviado['maxItems'])
        self.assertNotIn('min_items', enviado)
        self.assertIn('min_items', esquema)

    def test_contrato_compativel_com_sdk_real_sem_rede(self):
        # Import real: mocks de GenerativeModel não exercitam conversão protobuf.
        import google.generativeai as genai
        from relatorio_ssp import esquema_editorial, carregar_config
        for candidatos in [[{'id': 'ato-1'}], [{'id': 'ato-1'}, {'id': 'ato-2'}]]:
            with self.subTest(quantidade=len(candidatos)):
                modelo = genai.GenerativeModel('gemini-2.5-flash', generation_config={
                    'response_mime_type': 'application/json',
                    'response_schema': esquema_editorial(candidatos, carregar_config())})
                pedido = modelo._prepare_request(contents='fonte literal',
                    generation_config=None, safety_settings=None, tools=None, tool_config=None)
                self.assertEqual('models/gemini-2.5-flash', pedido.model)
                if len(candidatos) == 1:
                    self.assertEqual(1, pedido.generation_config.response_schema.max_items)
        esquema_invalido = esquema_editorial([{'id': 'ato-1'}], carregar_config())
        esquema_invalido['minItems'] = esquema_invalido.pop('min_items')
        with self.assertRaisesRegex(ValueError, 'minItems'):
            genai.GenerativeModel('gemini-2.5-flash', generation_config={
                'response_schema': esquema_invalido})

    def test_http_504_preserva_status_para_retry(self):
        sessao, resposta = self.resposta({}, 504)
        resposta.raise_for_status.side_effect = requests.HTTPError(response=resposta)
        with patch('gemini_ssp.requests.Session', return_value=sessao):
            with self.assertRaises(requests.HTTPError) as erro:
                gerar_extenso('gemini-2.5-flash', 'chave-teste', 'fonte', None)
        self.assertEqual(erro.exception.response.status_code, 504)

    def test_redirect_e_modelo_invalido_rejeitados(self):
        sessao, _ = self.resposta({}, 302)
        with patch('gemini_ssp.requests.Session', return_value=sessao):
            with self.assertRaises(ValueError):
                gerar_extenso('gemini-2.5-flash', 'chave-teste', 'fonte', None)
            with self.assertRaises(ValueError):
                gerar_extenso('../outro?key=segredo', 'chave-teste', 'fonte', None)


if __name__ == '__main__':
    unittest.main()
