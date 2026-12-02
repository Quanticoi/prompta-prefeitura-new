"""Entrypoint real com pandas; captura, spans PDF, Gemini e SMTP simulados.

Executar no ambiente de dependências existente da automação. Nenhuma rede/env real.
"""
import contextlib
import importlib
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime
from email import message_from_string
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlsplit

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
TEM_PANDAS = importlib.util.find_spec('pandas') is not None
if TEM_PANDAS:
    import pandas as pd
from test_relatorio import analise, analise_modelo
import relatorio_ssp as r


@unittest.skipUnless(TEM_PANDAS, 'Requer pandas do ambiente existente da automação')
class IntegracaoTests(unittest.TestCase):
    def setUp(self):
        self.patches = contextlib.ExitStack()
        self.addCleanup(self.patches.close)
        # Preserva a classe socket para imports como PySocks; bloqueia as conexões.
        self.patches.enter_context(patch('socket.socket.connect', side_effect=AssertionError('Rede real proibida')))
        self.patches.enter_context(patch('socket.socket.connect_ex', side_effect=AssertionError('Rede real proibida')))
        self.patches.enter_context(patch.dict(os.environ, {
            'GEMINI_API_KEY': 'chave-falsa-de-teste', 'GMAIL_USER': 'teste@example.invalid',
            'GMAIL_APP_PASSWORD': 'senha-falsa', 'AUTOMATION_RECIPIENTS_1': ' a@example.invalid, b@example.invalid ',
        }))
        self.genai = MagicMock()
        self.fitz = MagicMock()
        self.patches.enter_context(patch.dict(sys.modules, {
            'google': SimpleNamespace(generativeai=self.genai), 'google.generativeai': self.genai,
            'fitz': self.fitz, 'tqdm': SimpleNamespace(tqdm=lambda iterable, **_: iterable),
        }))
        sys.modules.pop('exec_diario_ssp', None)
        with contextlib.redirect_stdout(io.StringIO()):
            self.app = importlib.import_module('exec_diario_ssp')
        self.addCleanup(lambda: sys.modules.pop('exec_diario_ssp', None))
        self.temp = self.patches.enter_context(tempfile.TemporaryDirectory())
        self.app.PASTA_DOWNLOAD = self.temp
        self.app.ARQUIVO_SAIDA_CSV = str(Path(self.temp) / 'intermediario.csv')
        self.previa = self.patches.enter_context(patch.object(self.app, 'salvar_previa', wraps=self.app.salvar_previa))
        self.app.session = MagicMock()
        self.app.session.get.side_effect = self.resposta_api
        self.app.download_pdf = MagicMock(return_value='Sucesso: diário.pdf')
        self.patches.enter_context(patch('downloads.time.sleep'))
        self.app.processar_pdf_para_tabela = MagicMock(side_effect=self.frame)
        self.modelo = self.genai.GenerativeModel.return_value
        self.modelo.count_tokens.return_value.total_tokens = 1000
        self.respostas = MagicMock(side_effect=self.resposta_modelo)
        self.api = self.patches.enter_context(patch.object(self.app, 'gerar_extenso',
            side_effect=lambda modelo, chave, prompt, esquema, **kwargs:
                self.respostas(prompt, esquema=esquema, **kwargs)))

    @staticmethod
    def resposta_api(url, **kwargs):
        if '/journals?' in url:
            dados = {'items': [{'id': 1, 'name': 'Executivo'}]}
        elif '/sections?' in url:
            dados = {'items': [{'id': 2, 'name': 'Atos de Pessoal'}]}
        else:
            dados = {'url': 'https://doe.sp.gov.br/edicao.pdf'}
        return SimpleNamespace(json=lambda: dados, raise_for_status=lambda: None)

    @staticmethod
    def frame(path):
        frame = pd.DataFrame([{'ÓRGÃO': 'Secretaria da Segurança Pública', 'SETOR-ÓRGÃO': 'Polícia Civil',
            'ÁREA-SETOR-ÓRGÃO': None, 'Nome_decisao': 'Portaria',
            'Texto': 'Polícia Civil amplia DDM em Campinas.'}])
        frame.attrs['origens'] = [{'_pdf_path': path, '_pagina_inicio': 2, '_pagina_fim': 3}]
        return frame

    @staticmethod
    def resposta_modelo(prompt, **kwargs):
        from test_analise_unica import noticia, resposta
        regs, _ = json.JSONDecoder().raw_decode(prompt.split('PUBLICAÇÕES SELECIONADAS\n')[1])
        itens = [noticia(c | {'texto_integral': ''.join(t['texto'] for t in c['trechos_fonte'] if t['ref'] > 0)},
                         c['ref']) for c in regs]
        return SimpleNamespace(candidates=[SimpleNamespace(finish_reason=1)], text=resposta(itens))

    def executar(self):
        with contextlib.redirect_stdout(io.StringIO()):
            return self.app.main()

    def api_com_secao_ausente(self, secao_com_erro, status=404, sem_url=False):
        """Quatro cadernos-alvo e duas seções adicionais do Legislativo."""
        def api(url, **kwargs):
            query = parse_qs(urlsplit(url).query)
            if '/journals?' in url:
                dados = {'items': [{'id': 'exec', 'name': 'Executivo'}, {'id': 'leg', 'name': 'Legislativo'}]}
            elif '/sections?' in url:
                if query['journalId'] == ['exec']:
                    dados = {'items': [
                        {'id': 'normas', 'name': 'Atos Normativos'},
                        {'id': 'pessoal', 'name': 'Atos de Pessoal'},
                        {'id': 'gestao', 'name': 'Atos de Gestão e Despesas'},
                    ]}
                else:
                    dados = {'items': [
                        {'id': 'assembleia', 'name': 'Atos Legislativos e Parlamentares da Assembleia'},
                        {'id': 'administrativos', 'name': 'Atos Administrativos da Assembleia'},
                        {'id': '537aaf39-61f4-4542-a164-6f795a3d3753', 'name': 'Outra seção legislativa'},
                    ]}
            elif query['RootSectionId'] == [secao_com_erro]:
                if sem_url:
                    dados = {'url': None}
                else:
                    response = self.app.requests.Response()
                    response.status_code = status
                    response.url = url
                    response.raise_for_status()
            else:
                dados = {'url': 'https://doe.sp.gov.br/edicao.pdf'}
            return SimpleNamespace(json=lambda: dados, raise_for_status=lambda: None)
        return api

    def test_404_secao_fora_escopo_preserva_quatro_cadernos_ssp(self):
        self.app.session.get.side_effect = self.api_com_secao_ausente('537aaf39-61f4-4542-a164-6f795a3d3753')
        self.assertEqual(0, self.executar())
        self.assertEqual(5, self.app.download_pdf.call_count)
        self.assertEqual(4, self.app.processar_pdf_para_tabela.call_count)
        self.assertEqual(1, self.respostas.call_count)
        self.assertIn('amplia DDM', self.mensagem().get_payload()[0].get_payload(decode=True).decode())

    def test_cadernos_da_rotina_ssp_original_ate_as_fontes_do_email(self):
        secoes = {
            'Executivo': ['Atos Normativos', 'Atos de Pessoal', 'Atos de Gestão e Despesas'],
            'Legislativo': ['Atos Legislativos e Parlamentares da Assembleia', 'Atos Administrativos da Assembleia'],
            'Municípios': ['Atos Municipais'],
            'Empresarial': ['Atos Empresariais', 'Atos da Jucesp'],
        }
        indices = {s: i for i, s in enumerate(s for nomes in secoes.values() for s in nomes)}
        def catalogo(url, **kwargs):
            query = parse_qs(urlsplit(url).query)
            if '/journals?' in url:
                dados = {'items': [dict(id=j, name=j) for j in secoes]}
            elif '/sections?' in url:
                dados = {'items': [dict(id=indices[s], name=s) for s in secoes[query['journalId'][0]]]}
            else:
                dados = {'url': 'https://doe.sp.gov.br/secao-' + query['RootSectionId'][0] + '.pdf'}
            return SimpleNamespace(json=lambda: dados, raise_for_status=lambda: None)
        self.app.session.get.side_effect = catalogo
        self.assertEqual(0, self.executar())
        self.assertEqual(8, self.app.download_pdf.call_count)
        esperados = {f'{j} – {s}' for j, nomes in secoes.items() for s in nomes if indices[s] < 4}
        boletim = json.loads(next(Path(self.temp).glob('auditoria/*/boletim.json')).read_text(encoding='utf-8'))
        self.assertEqual(esperados, {f['caderno'] for a in boletim['rastreio'] for f in a['fontes']})
        for parte in self.mensagem().get_payload():
            corpo = parte.get_payload(decode=True).decode('utf-8')
            for i in indices.values():
                self.assertEqual(i < 4, f'https://doe.sp.gov.br/secao-{i}.pdf' in corpo)

    def test_404_caderno_alvo_impede_analise_e_retorna_erro(self):
        self.app.session.get.side_effect = self.api_com_secao_ausente('assembleia')
        self.assertEqual(1, self.executar())
        self.app.download_pdf.assert_not_called()
        self.respostas.assert_not_called()
        self.previa.assert_not_called()

    def test_erros_tecnicos_em_secao_adicional_nao_sao_mascarados(self):
        for status in (403, 429, 500, 503):
            with self.subTest(status=status):
                self.app.session.get.side_effect = self.api_com_secao_ausente('administrativos', status=status)
                self.assertEqual(1, self.executar())
                self.respostas.assert_not_called()
                self.previa.assert_not_called()

    def test_sem_url_so_e_tolerado_fora_dos_cadernos_alvo(self):
        self.app.session.get.side_effect = self.api_com_secao_ausente('administrativos', sem_url=True)
        self.assertEqual(0, self.executar())
        self.assertEqual(4, self.app.processar_pdf_para_tabela.call_count)
        self.previa.reset_mock()
        self.respostas.reset_mock()
        self.app.session.get.side_effect = self.api_com_secao_ausente('pessoal', sem_url=True)
        self.assertEqual(1, self.executar())
        self.respostas.assert_not_called()
        self.previa.assert_not_called()

    def mensagem(self):
        enviado = self.previa.call_args
        self.assertIsNotNone(enviado)
        return message_from_string(enviado.args[1])

    def test_edicao_de_70_itens_replay_dos_lotes_ate_o_smtp_simulado(self):
        pasta=RAIZ/'dev/reestruturacao-20261118/auditoria-runtime/20261118T225414430271'
        if not pasta.exists():
            self.skipTest('Auditoria da edição de referência indisponível')
        candidatos=json.loads((pasta/'candidatos.json').read_text(encoding='utf-8'))
        respostas={}
        def refs(prompt):
            registros=json.JSONDecoder().raw_decode(prompt.split('PUBLICAÇÕES SELECIONADAS\n')[1])[0]
            return tuple(c['ref'] for c in registros)
        for f in pasta.glob('resposta-*.json'):
            p=pasta/(f.stem.replace('resposta','prompt')+'.txt')
            respostas[refs(p.read_text(encoding='utf-8'))]=f.read_text(encoding='utf-8')
        self.respostas.side_effect=lambda prompt,**kw: SimpleNamespace(
            text=respostas[refs(prompt)],candidates=[SimpleNamespace(finish_reason=1)])
        with patch.object(self.app,'registrar_candidatos',return_value=candidatos):
            self.assertEqual(0,self.executar())
        b=json.loads(next(Path(self.temp).rglob('boletim.json')).read_text(encoding='utf-8'))
        self.assertEqual(len(candidatos),len(b['rastreio']))
        self.assertEqual(1,len(b['secoes']['ssp_gabinete']))
        topo=' '.join(i['resumo'] for i in b['secoes']['destaques'])
        self.assertIn('Piraju',topo)
        self.assertIn('Alunos-Soldados',topo)
        for parte in self.mensagem().get_payload():
            corpo=parte.get_payload(decode=True).decode('utf-8')
            self.assertIn('Turma 16/2026',corpo)
            self.assertIn('Turma 17/2026',corpo)
            self.assertEqual(1,corpo.count('180173-125/2026'))

    def test_caminho_completo_csv_compativel_mime_assunto_destinatarios(self):
        self.executar()
        self.assertEqual(['rui.lima@fsbholding.com.br'], self.app.EMAIL_DESTINATARIOS)
        self.assertEqual('gemini-2.5-flash', self.genai.GenerativeModel.call_args.args[0])
        self.assertEqual({'response_mime_type': 'application/json'},
                         self.genai.GenerativeModel.call_args.kwargs['generation_config'])
        self.assertEqual(180, self.api.call_args.kwargs['timeout'])
        esquema = self.respostas.call_args_list[0].kwargs['esquema']
        self.assertEqual('OBJECT', esquema['type'])
        self.assertEqual({'noticias', 'processuais', 'excluidos'}, set(esquema['required']))
        self.assertIn('avaliacao', esquema['properties']['noticias']['items']['required'])
        self.assertEqual(1, self.respostas.call_count)
        self.previa.assert_called_once()
        msg = self.mensagem()
        self.assertEqual('multipart/alternative', msg.get_content_type())
        self.assertEqual(['text/plain', 'text/html'], [p.get_content_type() for p in msg.get_payload()])
        plain, html = [p.get_payload(decode=True).decode('utf-8') for p in msg.get_payload()]
        for fato in ('amplia DDM', 'PDF do caderno, p. 2', '#page=2'):
            self.assertIn(fato, plain)
            self.assertIn(fato, html)
        from email.header import decode_header, make_header
        assunto = str(make_header(decode_header(msg['Subject'])))
        data = datetime.now(self.app.TIMEZONE_SP).strftime('%d/%m/%Y')
        self.assertEqual(f'Análise do Diário Oficial | SSP-SP - {data}', assunto)
        self.assertEqual(['ÓRGÃO', 'SETOR-ÓRGÃO', 'ÁREA-SETOR-ÓRGÃO', 'Nome_decisao', 'Texto'],
                         list(pd.read_csv(self.app.ARQUIVO_SAIDA_CSV).columns))

    def test_edicao_fixa_na_virada_do_dia_ignora_cache_e_auditoria_anteriores(self):
        from datetime import timedelta
        inicio = datetime.now(self.app.TIMEZONE_SP).replace(hour=23, minute=59, second=59)
        seguinte = inicio + timedelta(seconds=2)
        ontem = inicio - timedelta(days=1)
        nome = '_Executivo_Atos de Pessoal.pdf'
        antigo = Path(self.temp) / (ontem.strftime('%Y%m%d') + nome)
        antigo.write_bytes(b'arquivo sentinela')
        auditoria = Path(self.temp) / 'auditoria' / ontem.strftime('%Y%m%d')
        auditoria.mkdir(parents=True)
        (auditoria / 'candidatos.json').write_text('sentinela', encoding='utf-8')
        with patch.object(self.app, 'datetime') as relogio:
            relogio.now.side_effect = [inicio, seguinte]
            self.assertEqual(0, self.executar())
        for chamada in self.app.session.get.call_args_list:
            query = parse_qs(urlsplit(chamada.args[0]).query)
            self.assertEqual([inicio.date().isoformat()], query.get('date') or query['EditionDate'])
        atual = Path(self.temp) / (inicio.strftime('%Y%m%d') + nome)
        self.app.processar_pdf_para_tabela.assert_called_once_with(str(atual))
        from email.header import decode_header, make_header
        self.assertIn(inicio.strftime('%d/%m/%Y'), str(make_header(decode_header(self.mensagem()['Subject']))))
        self.assertEqual('sentinela', (auditoria / 'candidatos.json').read_text())

    def test_destinatarios_override_vazio_e_fallback(self):
        for valor, esperado in [('', ['rui.lima@fsbholding.com.br']), (None, ['rui.lima@fsbholding.com.br'])]:
            with self.subTest(valor=valor), patch.dict(os.environ):
                if valor is None:
                    os.environ.pop('AUTOMATION_RECIPIENTS_1', None)
                else:
                    os.environ['AUTOMATION_RECIPIENTS_1'] = valor
                with contextlib.redirect_stdout(io.StringIO()):
                    importlib.reload(self.app)
                self.assertEqual(esperado, self.app.EMAIL_DESTINATARIOS)

    def test_json_invalido_impede_smtp_apos_um_reparo(self):
        self.respostas.return_value = SimpleNamespace(candidates=[SimpleNamespace(finish_reason=1)], text='{')
        self.respostas.side_effect = None
        self.executar()
        self.assertEqual(2, self.respostas.call_count)
        self.previa.assert_not_called()

    def test_resposta_interrompida_impede_smtp(self):
        self.respostas.side_effect = None
        self.respostas.return_value = SimpleNamespace(candidates=[SimpleNamespace(finish_reason=2)], text='[]')
        self.executar()
        self.assertEqual(2, self.respostas.call_count)
        self.previa.assert_not_called()

    def test_excecao_modelo_impede_smtp(self):
        self.respostas.side_effect = RuntimeError('falha de API simulada')
        self.executar()
        self.previa.assert_not_called()

    def test_referencia_inexistente_impede_smtp_apos_correcao(self):
        def modelo(prompt, **kwargs):
            resposta = self.resposta_modelo(prompt, **kwargs)
            itens = json.loads(resposta.text)
            itens['noticias'][0]['fonte_inicio'] = 0
            resposta.text = r.serializar(itens)
            return resposta
        self.respostas.side_effect = modelo
        self.assertEqual(1, self.executar())
        self.assertEqual(2, self.respostas.call_count)
        self.previa.assert_not_called()

    def test_falhas_entrada_captura_extracao_bloqueiam_envio(self):
        casos = [
            ('sem entrada', lambda: setattr(self.app.session.get, 'side_effect', lambda *a, **k:
                SimpleNamespace(json=lambda: {'items': []}, raise_for_status=lambda: None))),
            ('download', lambda: setattr(self.app.download_pdf, 'return_value', 'Falha: arquivo')),
            ('extracao', lambda: setattr(self.app.processar_pdf_para_tabela, 'side_effect', lambda _: pd.DataFrame())),
            ('metadados', lambda: setattr(self.app.processar_pdf_para_tabela, 'side_effect', lambda p:
                pd.DataFrame(self.frame(p).to_dict('records')))),
        ]
        for nome, preparar in casos:
            with self.subTest(caso=nome):
                self.app.session.get.side_effect = self.resposta_api
                self.app.download_pdf.return_value = 'Sucesso: diário.pdf'
                self.app.processar_pdf_para_tabela.side_effect = self.frame
                preparar()
                self.executar()
                self.previa.assert_not_called()
                self.respostas.assert_not_called()

    def test_erro_http_no_segundo_caderno_nao_envia_parcial(self):
        def api(url, **kwargs):
            if '/sections?' in url:
                return SimpleNamespace(json=lambda: {'items': [
                    {'id': 2, 'name': 'Atos de Pessoal'}, {'id': 3, 'name': 'Atos Normativos'}]},
                    raise_for_status=lambda: None)
            if 'RootSectionId=3' in url:
                raise self.app.requests.exceptions.HTTPError('503')
            return self.resposta_api(url)
        self.app.session.get.side_effect = api
        self.executar()
        self.app.download_pdf.assert_not_called()
        self.previa.assert_not_called()

    def test_exclusao_editorial_completa_envia_mensagem_breve(self):
        def modelo(prompt, **kwargs):
            resposta = self.resposta_modelo(prompt)
            itens = json.loads(resposta.text)
            resposta.text = r.serializar(dict(noticias=[], processuais=[],
                excluidos=[dict(motivo='Rotina', refs=[n['ref'] for n in itens['noticias']])]))
            return resposta
        self.respostas.side_effect = modelo
        self.executar()
        plain = self.mensagem().get_payload()[0].get_payload(decode=True).decode('utf-8')
        self.assertEqual(r.VAZIO, plain)

    def test_extrator_paginas_fisicas_sem_mudar_colunas_ou_primeira_pagina(self):
        # Restaura somente a função real de extração; os spans simulam a hierarquia original.
        with contextlib.redirect_stdout(io.StringIO()):
            app = importlib.reload(self.app)

        def span(texto, font, size, y):
            return {'text': texto, 'font': font, 'size': size, 'color': 0, 'bbox': [0, y, 100, y + 8]}

        def page(spans):
            return SimpleNamespace(get_text=lambda _: {'blocks': [{'lines': [{'spans': spans}]}]},
                                   get_drawings=lambda: [], rect=SimpleNamespace(height=800))

        capa = MagicMock()
        capa.get_text.side_effect = AssertionError('A primeira página deve continuar ignorada')
        paginas = [capa, page([
            span('Secretaria da Segurança Pública', 'FiraSansCondensed-Bold', 14, 10),
            span('Polícia Civil', 'FiraSansCondensed-Bold', 12, 30),
            span('Portaria de expansão', 'FiraSansCondensed-SemiBo', 10, 50),
            span('Amplia DDM.', 'FiraSans', 9, 70),
        ]), page([span('Em Campinas.', 'FiraSans', 9, 10),
                  span('Portaria seguinte', 'FiraSansCondensed-SemiBo', 10, 30),
                  span('Capacitação operacional.', 'FiraSans', 9, 50)])]
        doc = MagicMock()
        doc.__len__.return_value = len(paginas)
        doc.__getitem__.side_effect = paginas.__getitem__
        self.fitz.open.return_value = doc
        frame = app.processar_pdf_para_tabela('amostra.pdf')
        self.assertEqual(2, len(frame))
        self.assertEqual('Amplia DDM. Em Campinas.', frame.iloc[0]['Texto'])
        self.assertEqual([2, 3], [m['_pagina_inicio'] for m in frame.attrs['origens']])
        self.assertEqual([3, 3], [m['_pagina_fim'] for m in frame.attrs['origens']])
        self.assertEqual(5, len(frame.columns))
        capa.get_text.assert_not_called()
        doc.close.assert_called_once()

    def test_timeout_transitorio_modelo_repete_e_conclui(self):
        class TimeoutAPI(Exception):
            code = 504

        chamadas = 0
        def modelo(prompt, **kwargs):
            nonlocal chamadas
            chamadas += 1
            if chamadas == 1:
                raise TimeoutAPI('timeout')
            return self.resposta_modelo(prompt, **kwargs)

        self.respostas.side_effect = modelo
        with patch.object(self.app.time, 'sleep'):
            self.assertEqual(0, self.executar())
        self.assertEqual(2, chamadas)
        self.previa.assert_called_once()

    def test_timeout_persistente_modelo_limita_tentativas_sem_email(self):
        class TimeoutAPI(Exception):
            code = 504

        self.respostas.side_effect = TimeoutAPI('timeout')
        with patch.object(self.app.time, 'sleep'):
            self.assertEqual(1, self.executar())
        self.assertEqual(3, self.respostas.call_count)
        self.previa.assert_not_called()

    def test_entrada_extensa_usa_rest_preservando_validacao_e_envio(self):
        with patch.object(
                self.app, 'gerar_extenso', side_effect=lambda modelo, chave, prompt, esquema, **kwargs:
                    self.resposta_modelo(prompt, generation_config={'response_schema': esquema})) as rest:
            self.assertEqual(0, self.executar())
        self.assertEqual(1, rest.call_count)
        self.respostas.assert_not_called()
        self.previa.assert_called_once()

    def test_entrada_extensa_http_504_repete_sem_perder_validadores(self):
        chamadas = 0
        def resposta(modelo, chave, prompt, esquema, **kwargs):
            nonlocal chamadas
            chamadas += 1
            if chamadas == 1:
                http = self.app.requests.Response()
                http.status_code = 504
                raise self.app.requests.HTTPError(response=http)
            return self.resposta_modelo(prompt, generation_config={'response_schema': esquema})
        with patch.object(
                self.app, 'gerar_extenso', side_effect=resposta), patch.object(self.app.time, 'sleep'):
            self.assertEqual(0, self.executar())
        self.assertEqual(2, chamadas)
        self.previa.assert_called_once()

    def test_cnj_colado_percorre_entrypoint_sem_reparos_e_smtp_simulado(self):
        # Fatos sintéticos; grafias numéricas dos três erros reais de 18/11.
        from test_numeros_pdf import NUMEROS
        def frame(path):
            dados=[{'ÓRGÃO':'Polícia Civil','SETOR-ÓRGÃO':'Gabinete',
                    'ÁREA-SETOR-ÓRGÃO':None,'Nome_decisao':'Portaria',
                    'Texto':'Polícia Civil amplia DDM em Campinas. Processo nº'+n+',em trâmite.'}
                   for n in NUMEROS]
            df=pd.DataFrame(dados)
            df.attrs['origens']=[{'_pdf_path':path,'_pagina_inicio':i+1,'_pagina_fim':i+1}
                                for i in range(len(dados))]
            return df
        def modelo(prompt, **kwargs):
            from test_analise_unica import noticia, resposta
            regs=json.JSONDecoder().raw_decode(prompt.split('PUBLICAÇÕES SELECIONADAS\n')[1])[0]
            itens=[]
            for c in regs:
                fonte=''.join(t['texto'] for t in c['trechos_fonte'])
                numero=next(n for n in NUMEROS if n in fonte)
                item = noticia(c | {'texto_integral': fonte}, c['ref'])
                item['resumo'] = 'Polícia Civil amplia DDM em Campinas. Processo '+numero+'.'
                itens.append(item)
            return SimpleNamespace(candidates=[SimpleNamespace(finish_reason=1)],text=resposta(itens))
        self.app.processar_pdf_para_tabela.side_effect=frame
        self.respostas.side_effect=modelo
        self.assertEqual(0,self.executar())
        self.assertEqual(1,self.respostas.call_count)
        self.previa.assert_called_once()
        self.assertIn('amplia DDM',self.mensagem().get_payload()[0].get_payload(decode=True).decode())

    def test_avaliacao_editorial_incompleta_bloqueia_email(self):
        def modelo(prompt, **kwargs):
            resposta = self.resposta_modelo(prompt, **kwargs)
            dados = json.loads(resposta.text)
            dados['noticias'][0].pop('avaliacao')
            resposta.text = r.serializar(dados)
            return resposta
        self.respostas.side_effect = modelo
        self.assertEqual(1, self.executar())
        self.assertEqual(2, self.respostas.call_count)
        self.previa.assert_not_called()

    def test_redirect_inseguro_e_url_expirada_bloqueiam_download(self):
        import downloads
        with contextlib.redirect_stdout(io.StringIO()):
            app = importlib.reload(self.app)
        client = MagicMock()
        client.get.return_value = SimpleNamespace(status_code=302,
            headers={'Location': 'https://malicioso.example/arquivo.pdf'}, close=lambda: None)
        app.MAX_RETRIES = 1
        with patch.object(downloads.requests, 'Session') as session, contextlib.redirect_stdout(io.StringIO()):
            session.return_value.__enter__.return_value = client
            retorno = app.download_pdf('https://doe.sp.gov.br/arquivo.pdf', str(Path(self.temp) / 'a.pdf'))
        self.assertIn('Falha:', retorno)
        self.assertEqual(1, client.get.call_count)
        client.get.return_value = SimpleNamespace(status_code=403, headers={}, close=lambda: None,
            raise_for_status=MagicMock(side_effect=app.requests.exceptions.HTTPError('403 URL expirada')))
        with patch.object(downloads.requests, 'Session') as session, contextlib.redirect_stdout(io.StringIO()):
            session.return_value.__enter__.return_value = client
            retorno = app.download_pdf('https://doe.sp.gov.br/arquivo.pdf', str(Path(self.temp) / 'a.pdf'))
        self.assertIn('Falha:', retorno)
        self.previa.assert_not_called()


if __name__ == '__main__':
    unittest.main()
