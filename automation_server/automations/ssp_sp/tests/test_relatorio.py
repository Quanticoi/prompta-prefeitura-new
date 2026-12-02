"""Fixtures editoriais sintéticas; não constituem avaliação do Gemini real."""
import json
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
import relatorio_ssp as r
from regras_negocio import carregar_regras, selecionar_publicacao, preparar_contexto


def candidato(id="ato-1", texto="Polícia Civil amplia DDM em Campinas.", pagina=2):
    return {"id": id, "data_edicao": "2026-10-22", "orgao": "Polícia Civil",
            "setor": "Gabinete", "decisao": "Portaria", "texto_integral": texto,
            "fontes": [{"url_pdf": "https://doe.sp.gov.br/edicao.pdf", "url_ato": None,
                        "pagina_inicio": pagina, "pagina_fim": pagina}],
            "numero_processo": None, "corporacao": None}


def analise(c, **alteracoes):
    return {"id": c["id"], "incluir": True, "editoria": "policia_civil", "prioridade": "normal",
            "resumo": c["texto_integral"], "impacto": None, "tipo_agrupamento": None,
            "numero_processo": None, "corporacao": "PC", "evidencia": c["texto_integral"],
            "motivo_editorial": "Mudança operacional documentada", **alteracoes}


def analise_modelo(c, **alteracoes):
    fonte = c.get('texto_integral', ''.join(t['texto'] for t in c.get('trechos_fonte', [])))
    item = analise(c | {'texto_integral': fonte}, **alteracoes)
    item.pop('evidencia')
    return item | {'fonte_inicio': 1, 'fonte_fim': len(c.get('trechos_fonte', [fonte]))}


def fixture_editorial():
    textos = [
        "Polícia Civil compra papel de escritório para rotina administrativa.",
        "Polícia Civil amplia DDM em Campinas.",
        "Polícia Militar contrata manutenção estratégica de helicópteros.",
        "Edital 238: Polícia Militar convoca no IPM 13BPMI-012/095/26.",
        "Edital 239: Polícia Militar convoca no IPM 13BPMI-012/095/26.",
        "Polícia Militar determina expulsão em decisão definitiva.",
        "Polícia Militar decide absolvição no processo 123/2026.",
        "Projeto de Lei 884/2026 sobre segurança pública segue em tramitação.",
        "Bombeiros publicam auto de infração do IFSP.",
    ]
    candidatos = [candidato(str(i), texto, i + 2) for i, texto in enumerate(textos)]
    analises = [analise(c) for c in candidatos]
    analises[0].update(incluir=False, resumo="", motivo_editorial="Compra rotineira")
    analises[1].update(prioridade="destaque")
    analises[2].update(corporacao="PM", editoria="policia_militar")
    for i in (3, 4):
        analises[i].update(corporacao="PM", editoria="policia_militar",
                           numero_processo="13BPMI-012/095/26", tipo_agrupamento="movimentacao_processual")
    analises[5].update(corporacao="PM", tipo_agrupamento="expulsao")
    analises[6].update(corporacao="PM", tipo_agrupamento="absolvicao", numero_processo="123/2026")
    analises[7].update(corporacao=None, editoria="outros_orgaos_poderes")
    analises[8].update(corporacao="CB", editoria="policia_tecnico_cientifica_bombeiros")
    return candidatos, analises


class RelatorioTests(unittest.TestCase):
    def test_plc_em_pauta_nao_e_rejeitado_por_abreviacao(self):
        c = candidato(texto='Discussão e votação do Projeto de Lei Complementar 34/2025 sobre segurança pessoal.')
        a = analise(c, corporacao=None, resumo='PLC 34/2025 sobre segurança pessoal consta da pauta de discussão e votação.')
        r.validar_resposta(r.serializar([a]), [c], r.carregar_config())
        a['resumo'] = 'PLC 34/2025 entra em vigor para segurança pessoal.'
        with self.assertRaisesRegex(r.ErroRelatorio, 'Estágio'):
            r.validar_resposta(r.serializar([a]), [c], r.carregar_config())

    def test_esquema_ato_unico_impede_multiplicar_mesmo_id(self):
        c = candidato()
        esquema = r.esquema_editorial([c], r.carregar_config())
        self.assertEqual(1, esquema['min_items'])
        self.assertEqual(1, esquema['max_items'])
        lote = r.esquema_editorial([c, candidato(id='ato-2')], r.carregar_config())
        self.assertNotIn('max_items', lote)

    def test_sei_colado_a_que_na_fonte_preserva_numero_e_evidencia(self):
        numero = '058.00028215/2026-31'
        # Regressão real: candidato 12d02234e0f4, edição 17/11/2026.
        fonte = ('Corregedoria Geral da Polícia Civil. Durante esse período, será liberado '
                 'o acesso externo ao Processo SEInº ' + numero + 'que poderá ser acessado '
                 'por intermédio do e-mail informado na procuração.')
        c = candidato(texto=fonte)
        a = analise(c, resumo='Polícia Civil libera acesso ao processo ' + numero + '.',
                    numero_processo=numero, tipo_agrupamento='movimentacao_processual')
        saida = self.validar([a], [c])[0]
        self.assertEqual(numero, saida['numero_processo'])
        self.assertEqual(fonte, saida['evidencia'])
        self.assertEqual(fonte, c['texto_integral'])
        self.assertTrue(r.processo_presente(numero, fonte))
        self.assertIn(numero, r.numeros(fonte))

    def test_normalizacao_sei_nao_libera_numero_alterado_ou_sufixo_arbitrario(self):
        numero = '058.00028215/2026-31'
        for fonte in ('SEInº ' + numero + 'questao', 'SEInº ' + numero + 'A',
                      'SEInº ' + numero + '0que', 'SEInº ' + numero + '-1que',
                      'Identificador ' + numero + 'que', 'SEInº 058.00028216/2026-31que'):
            with self.subTest(fonte=fonte):
                c = candidato(texto='Polícia Civil notifica no processo ' + fonte + '.')
                self.assertFalse(r.processo_presente(numero, fonte))
                with self.assertRaisesRegex(r.ErroRelatorio, 'Números sem evidência'):
                    self.validar([analise(c, resumo='Polícia Civil notifica no processo ' + numero + '.')], [c])

    def test_valores_com_espacos_sao_formatados_sem_alterar_fonte_ou_ids(self):
        for original, esperado in [('R$ 4.429.90 5,92', 'R$ 4.429.905,92'),
                                   ('R$ 4.637, 95', 'R$ 4.637,95'),
                                   ('R$ 690,0 0', 'R$ 690,00')]:
            c = candidato(texto='Polícia Civil adquire equipamento por ' + original + '.')
            a = analise(c)
            boletim = r.montar_boletim([c], [a], c['data_edicao'], r.carregar_config())
            texto, html = r.renderizar(boletim, r.carregar_config())
            self.assertIn(esperado, texto)
            self.assertIn(esperado, html)
            self.assertIn(original, a['resumo'])
            self.assertEqual(c['texto_integral'], a['evidencia'])
        for texto in ('Processo 4.429.90 5/2026', 'R$ 1.23,45', 'R$ 12,345',
                      'R$ 10,00 e R$ 20,00', 'R$ 4.637, 9'):
            self.assertEqual(texto, r.formatar_valores_monetarios(texto))

    def test_data_por_extenso_exige_mesmo_dia_mes_e_ano(self):
        c = candidato(texto='Polícia Civil realizará audiência em 19/11/2026.')
        for data in ('19 de novembro', '19 de novembro de 2026'):
            self.validar([analise(c, resumo='Polícia Civil realizará audiência em ' + data + '.')], [c])
        for data in ('20 de novembro', '19 de dezembro', '19 de novembro de 2027'):
            with self.assertRaisesRegex(r.ErroRelatorio, 'Números sem evidência'):
                self.validar([analise(c, resumo='Polícia Civil realizará audiência em ' + data + '.')], [c])
        self.assertEqual([], r.datas_escritas('Processo 999/19/11/2026-1'))
        self.assertEqual([], r.datas_escritas('31/02/2026'))

    def test_impacto_opcional_fora_do_formato_e_removido_sem_reescrever_fatos(self):
        c = candidato()
        for prioridade, impacto in [('normal', 'Comentário opcional.'), ('destaque', 'x' * 181)]:
            a = analise(c, prioridade=prioridade, impacto=impacto)
            saida = self.validar([a], [c])[0]
            self.assertIsNone(saida['impacto'])
            self.assertEqual(c['texto_integral'], saida['resumo'])
        with self.assertRaisesRegex(r.ErroRelatorio, 'Números sem evidência'):
            self.validar([analise(c, prioridade='destaque', impacto='Inclui 999 vagas novas.')], [c])

    def test_batalhao_ambiental_na_hierarquia_comprova_pm(self):
        c = candidato(texto='Conselho de Disciplina registra a oitiva de testemunha.')
        c.update(orgao='SECRETARIA DA SEGURANÇA PÚBLICA',
                 setor='5º BATALHÃO DE POLÍCIA AMBIENTAL - CAMPINAS')
        a = analise(c, corporacao='PM', editoria='policia_militar',
                    tipo_agrupamento='movimentacao_processual')
        self.validar([a], [c])
        # Menção incidental no corpo não prova a unidade autora.
        c.update(orgao='EMPRESA', setor='ADMINISTRAÇÃO',
                 texto_integral='A empresa menciona o 5º BATALHÃO DE POLÍCIA AMBIENTAL.')
        a = analise(c, corporacao='PM')
        with self.assertRaisesRegex(r.ErroRelatorio, 'Corporação sem evidência'):
            self.validar([a], [c])

    def test_indicacao_legislativa_preserva_proposta_e_origem_antes_de_validar(self):
        c = candidato(texto='A Assembleia indica ao Executivo a apresentação de Projeto de Lei para unificar postos da Polícia Militar.')
        c.update(orgao='EXPEDIENTE', setor='INDICAÇÕES')
        c['fontes'][0]['caderno'] = 'Legislativo – Atos Legislativos e Parlamentares da Assembleia'
        a = analise(c, editoria='ssp_gabinete', corporacao=None,
                    resumo='A Assembleia propõe a unificação de postos da Polícia Militar.')
        saida = self.validar([a], [c])
        self.assertEqual('outros_orgaos_poderes', saida[0]['editoria'])
        self.assertEqual(a['resumo'], saida[0]['resumo'])
        for resumo in ('A unificação entra em vigor.', 'A lei aprovada unifica postos da Polícia Militar.'):
            with self.assertRaisesRegex(r.ErroRelatorio, 'Estágio'):
                self.validar([a | {'resumo': resumo}], [c])

    def test_identificador_multiplo_ou_nao_comprovado_conta_publicacao(self):
        c = candidato(texto='Polícia Civil publica intimações nos processos disciplinares 001/2026 e 002/2026.')
        for numero in ('001/2026; 002/2026', '999/2026'):
            a = analise(c, tipo_agrupamento='movimentacao_processual', numero_processo=numero)
            saida = self.validar([a], [c])
            self.assertIsNone(saida[0]['numero_processo'])
            b = r.montar_boletim([c], saida, c['data_edicao'], self.config)
            self.assertEqual(1, b['secoes']['processos'][0]['quantidade'])
            self.assertIn('publicação', b['secoes']['processos'][0]['resumo'])
            with self.assertRaisesRegex(r.ErroRelatorio, 'Números sem evidência'):
                self.validar([a | {'resumo': 'Polícia Civil intima no processo 999/2026.'}], [c])

    def test_unidade_no_interessado_prova_corporacao_mas_mencao_nao(self):
        c = candidato(texto='Interessado: UGE 180298 - DELEGACIA SECCIONAL DE POLÍCIA DE SERTÃOZINHO '
                            'Assunto: compra de sacos plásticos. Revogada a dispensa.')
        c.update(orgao='NEGÓCIOS PÚBLICOS', setor='SETOR DE FINANÇAS')
        a = analise(c, resumo='Revogada a dispensa de compra de sacos plásticos.')
        self.validar([a], [c])
        c['texto_integral'] = 'A empresa cita a DELEGACIA SECCIONAL DE POLÍCIA DE SERTÃOZINHO.'
        a = analise(c)
        with self.assertRaisesRegex(r.ErroRelatorio, 'Corporação sem evidência'):
            self.validar([a], [c])

    def test_descartado_nao_bloqueia_por_metadados_que_nao_serao_publicados(self):
        c = candidato(texto='Compra rotineira de sacos plásticos.')
        c.update(orgao='NEGÓCIOS PÚBLICOS', setor='SETOR DE FINANÇAS')
        a = analise(c, incluir=False, corporacao='PC', numero_processo='999/2026',
                    resumo='Polícia Civil compra 999 sacos.', tipo_agrupamento='expulsao')
        saida = self.validar([a], [c])
        self.assertFalse(saida[0]['incluir'])
        self.assertEqual('', saida[0]['resumo'])
        self.assertIsNone(saida[0]['corporacao'])
        self.assertIsNone(saida[0]['numero_processo'])
        self.assertEqual(a['motivo_editorial'], saida[0]['motivo_editorial'])
        with self.assertRaises(r.ErroRelatorio):
            self.validar([a | {'incluir': True}], [c])
        with self.assertRaisesRegex(r.ErroRelatorio, 'literal'):
            self.validar([a | {'evidencia': 'fonte inventada'}], [c])
        with self.assertRaisesRegex(r.ErroRelatorio, 'Cobertura incompleta'):
            self.validar([a], [c, candidato('outro')])

    def test_pronunciamento_recebe_contexto_da_fonte_sem_depender_do_verbo(self):
        c = candidato(texto='O deputado Reis afirmou em pronunciamento que a PEC 18 foi aprovada.')
        c.update(orgao='DEBATES', setor='SESSÃO ORDINÁRIA')
        a = analise(c, corporacao=None, editoria='outros_orgaos_poderes',
                    resumo='Aprovada a PEC 18.')
        for resumo in ('Aprovada a PEC 18.', 'O deputado Reis comentou a aprovação da PEC 18.',
                       'Em pronunciamento, o deputado Reis afirmou que a PEC 18 foi aprovada.'):
            for prioridade in ('normal', 'destaque', 'sensivel'):
                a.update(resumo=resumo, prioridade=prioridade)
                b = r.montar_boletim([c], [a], c['data_edicao'], self.config)
                texto, html = r.renderizar(b, self.config)
                self.assertIn('Pronunciamento parlamentar registrado no Diário: ' + resumo, texto)
                self.assertIn('Pronunciamento parlamentar registrado no Diário: ' + resumo, html)
        c['orgao'] = 'ASSEMBLEIA LEGISLATIVA'
        b = r.montar_boletim([c], [a], c['data_edicao'], self.config)
        self.assertNotIn('Pronunciamento parlamentar registrado', r.renderizar(b, self.config)[0])

    def test_discurso_nao_entra_em_contagem_de_processos(self):
        c = candidato(texto='Polícia Civil: deputado comentou o processo disciplinar 001/2026.')
        c.update(orgao='DEBATES')
        a = analise(c, tipo_agrupamento='movimentacao_processual', numero_processo='001/2026')
        b = r.montar_boletim([c], [a], c['data_edicao'], self.config)
        self.assertEqual([], b['secoes']['processos'])
        self.assertIn('Pronunciamento parlamentar registrado', r.renderizar(b, self.config)[0])

    def setUp(self):
        self.config = r.carregar_config()
        self.template = (RAIZ / "prompt_ssp.txt").read_text(encoding="utf-8-sig")

    def validar(self, itens, candidatos):
        return r.validar_resposta(json.dumps(itens), candidatos, self.config)

    def test_contrato_interpolacao_e_escape(self):
        c = candidato(texto='Polícia Civil publica {} <script>alert("x")</script>.')
        prompt = self.template.format(publicacoes=r.serializar([c]))
        self.assertIn('<script>', prompt)
        b = r.montar_boletim([c], [analise(c)], "2026-10-22", self.config)
        texto, html = r.renderizar(b, self.config)
        self.assertIn(c['texto_integral'], texto)
        self.assertNotIn('<script>', html)
        self.assertIn('&lt;script&gt;', html)
        self.assertIn('#page=2', html)
        self.assertNotIn('Interpretação:', html)

    def test_35_candidatos_sem_corte(self):
        cs = [candidato(str(i), "Polícia Civil amplia DDM. " + "x" * 2100) for i in range(35)]
        chamadas = []

        def gerar(prompt, **kwargs):
            registros = json.loads(prompt.split('PUBLICAÇÕES SELECIONADAS\n')[1])
            chamadas.extend(registros)
            return r.serializar([analise_modelo(c, resumo="Polícia Civil amplia DDM.") for c in registros])

        saida = r.analisar_candidatos(cs, self.template, gerar, self.config)
        self.assertEqual({c['id'] for c in cs}, {c['id'] for c in saida})
        self.assertEqual(35, len(chamadas))
        self.assertEqual([c['texto_integral'] for c in cs], [''.join(t['texto'] for t in c['trechos_fonte']) for c in chamadas])

    def test_contexto_em_lotes_completos(self):
        cs = [r.dados_modelo(candidato(str(i)), self.config) for i in range(35)]
        lotes = preparar_contexto(cs, self.template, self.config)
        self.assertEqual(cs, [c for lote in lotes for c in lote])
        self.assertTrue(all(len(lote) <= self.config['max_candidatos_lote'] for lote in lotes))

    def test_segmentos_consolidados_antes_da_decisao(self):
        self.config['orcamento_consolidado_caracteres'] = self.config['orcamento_caracteres']
        texto = ("Polícia Civil amplia DDM. " + 'abc "{}" ' * 3000) * 3
        c = candidato(texto=texto)
        segmentos, decisoes = [], []

        def gerar(prompt, **kwargs):
            if 'Dados: ' in prompt:
                reg = json.loads(prompt.split('Dados: ')[1])
                segmentos.append(reg)
                return r.serializar({"id": c['id'], "parte": reg['parte'],
                                     "total_partes": reg['total_partes'], "faixas": [{'inicio': 1, 'fim': 1}]})
            regs = json.loads(prompt.split('PUBLICAÇÕES SELECIONADAS\n')[1])
            decisoes.extend(regs)
            return r.serializar([analise_modelo(regs[0], resumo="Polícia Civil amplia DDM.")])

        saida = r.analisar_candidatos([c], self.template, gerar, self.config)
        self.assertGreater(len(segmentos), 1)
        self.assertEqual(texto, ''.join(b['texto'] for s in segmentos for b in s['blocos_fonte']))
        self.assertEqual(list(range(1, len(segmentos) + 1)), [s['parte'] for s in segmentos])
        self.assertEqual(1, len(decisoes))
        self.assertEqual(1, len(saida))

    def test_segmento_incompleto_bloqueia(self):
        self.config['orcamento_consolidado_caracteres'] = self.config['orcamento_caracteres']
        c = candidato(texto="Polícia Civil. " * 10000)
        chamadas = []

        def gerar(prompt, **kwargs):
            chamadas.append(prompt)
            return '{"id":"desconhecido","parte":1,"total_partes":2,"trechos":["falso"]}'

        with self.assertRaises(r.ErroRelatorio):
            r.analisar_candidatos([c], self.template, gerar, self.config)
        self.assertEqual(2, len(chamadas))

    def test_ato_extenso_que_cabe_vai_integral_sem_chamada_intermediaria(self):
        texto = 'Polícia Civil amplia DDM. ' + ''.join(f'Registro {i}: assunto SSP. ' for i in range(6500))
        grande = candidato('grande', texto)
        cs = [candidato('antes', 'Polícia Civil amplia DDM.'), grande,
              candidato('depois', 'Polícia Civil amplia DDM.')]
        segmentos, lotes = [], []

        def gerar(prompt, **kwargs):
            if 'Dados: ' in prompt:
                reg = json.loads(prompt.split('Dados: ')[1])
                segmentos.append(''.join(b['texto'] for b in reg['blocos_fonte']))
                return r.serializar({k: reg[k] for k in ('id', 'parte', 'total_partes')} |
                                    {'faixas': [{'inicio': 1, 'fim': len(reg['blocos_fonte'])}]})
            regs = json.loads(prompt.split('PUBLICAÇÕES SELECIONADAS\n')[1])
            lotes.append(regs)
            return r.serializar([analise_modelo(c, resumo='Polícia Civil amplia DDM.') for c in regs])

        saida = r.analisar_candidatos(cs, self.template, gerar, self.config)
        self.assertEqual([], segmentos)
        self.assertCountEqual([['antes'], ['grande'], ['depois']], [[c['id'] for c in lote] for lote in lotes])
        grande = next(lote[0] for lote in lotes if lote[0]['id'] == 'grande')
        self.assertEqual(texto, ''.join(t['texto'] for t in grande['trechos_fonte']))
        self.assertEqual(['antes', 'grande', 'depois'], [a['id'] for a in saida])
        self.assertEqual(3, len(saida))

        # O teto especial continua bloqueando antes de qualquer decisão parcial.
        self.config['orcamento_consolidado_caracteres'] = self.config['orcamento_caracteres']
        lotes.clear()
        with self.assertRaisesRegex(r.ErroRelatorio, 'Consolidação excede'):
            r.analisar_candidatos(cs, self.template, gerar, self.config)
        self.assertEqual([], lotes)

    def test_orcamento_maior_nao_dispensa_segmentacao(self):
        reg = r.dados_modelo(candidato(texto='x' * (self.config['orcamento_caracteres'] + 2000)), self.config)
        with self.assertRaises(r.ErroRelatorio):
            r.preparar_lotes([reg], self.template, self.config)

    def test_correcao_segmento_rejeita_referencia_inexistente(self):
        self.config.update(orcamento_caracteres=48000, reserva_saida_caracteres=12000)
        self.config['orcamento_consolidado_caracteres'] = self.config['orcamento_caracteres']
        c = candidato(texto='Polícia Civil amplia DDM. ' + 'abc ' * 10000)
        correcoes = []

        def gerar(prompt, **kwargs):
            if 'Dados: ' in prompt:
                reg, _ = json.JSONDecoder().raw_decode(prompt.split('Dados: ')[1])
                faixas = [{'inicio': 1, 'fim': 1}]
                if reg['parte'] == 1:
                    if '\nCORREÇÃO:' in prompt:
                        correcoes.append(prompt)
                    else:
                        faixas = [{'inicio': 0, 'fim': 9999}]
                return r.serializar({k: reg[k] for k in ('id', 'parte', 'total_partes')} |
                                    {'faixas': faixas})
            regs = json.loads(prompt.split('PUBLICAÇÕES SELECIONADAS\n')[1])
            return r.serializar([analise_modelo(regs[0], resumo='Polícia Civil amplia DDM.')])

        self.assertEqual(1, len(r.analisar_candidatos([c], self.template, gerar, self.config)))
        self.assertEqual(1, len(correcoes))
        for trecho in ('Faixa inválida', 'inicio <= fim', 'não envie texto'):
            self.assertIn(trecho, correcoes[0])

    def test_blocos_preservam_grafia_e_espacos_do_trecho_que_falhou(self):
        self.config.update(orcamento_caracteres=48000, reserva_saida_caracteres=12000)
        texto = ('perderá o direito de participar de leilões públicos realizados por esta Seccional '
                 'e, ainda, declarado inidôneo, nos termos  da lei.\n') * 500
        c = candidato(texto=texto)
        fontes = []
        def gerar(prompt, **kwargs):
            reg = json.loads(prompt.split('Dados: ')[1])
            fontes.append(reg)
            return r.serializar({k: reg[k] for k in ('id', 'parte', 'total_partes')} |
                                {'faixas': [{'inicio': 1, 'fim': 2}, {'inicio': 2, 'fim': 3},
                                            {'inicio': 5, 'fim': 5}]})
        resultado = r.consolidar_ato_grande(c, self.template, gerar, self.config)
        self.assertEqual(texto, ''.join(b['texto'] for s in fontes for b in s['blocos_fonte']))
        self.assertTrue(all(t in texto for t in resultado['trechos_literais']))
        esperado = ''.join(b['texto'] for b in fontes[0]['blocos_fonte'][:3])
        self.assertEqual(esperado, resultado['trechos_literais'][0])

    def test_faixa_segmento_nao_aceita_booleano_inversao_ou_texto(self):
        c = candidato(texto='Polícia Civil. ' * 5000)
        for faixas in ([{'inicio': True, 'fim': 1}], [{'inicio': 2, 'fim': 1}],
                       ['texto inventado'], [], [{'inicio': 1, 'fim': 9999}]):
            chamadas = []
            def gerar(prompt, **kwargs):
                chamadas.append(prompt)
                reg, _ = json.JSONDecoder().raw_decode(prompt.split('Dados: ')[1])
                return r.serializar({k: reg[k] for k in ('id', 'parte', 'total_partes')} | {'faixas': faixas})
            with self.assertRaises(r.ErroRelatorio):
                r.consolidar_ato_grande(c, self.template, gerar, self.config)
            self.assertEqual(2, len(chamadas))

    def test_correcao_limitada_e_recuperacao(self):
        c = candidato()
        respostas = iter(['JSON inválido', r.serializar([analise_modelo(c)])])
        self.assertEqual(1, len(r.analisar_candidatos([c], self.template, lambda _, **kwargs: next(respostas), self.config)))
        chamadas = []
        with self.assertRaises(r.ErroRelatorio):
            r.analisar_candidatos([c], self.template, lambda p, **kwargs: chamadas.append(p) or '[]', self.config)
        self.assertEqual(3, len(chamadas))

    def test_segundo_reparo_usa_ultima_resposta_sem_acumular_contexto(self):
        c = candidato()
        primeira = r.serializar([analise_modelo(c, resumo='Polícia Civil publica 999.')])
        segunda = r.serializar([analise_modelo(c, resumo='Polícia Civil publica 888.')])
        respostas = iter([primeira, segunda, r.serializar([analise_modelo(c)])])
        prompts = []
        def gerar(prompt, **kwargs):
            prompts.append(prompt)
            return next(respostas)
        resultado = r.analisar_candidatos([c], self.template, gerar, self.config)
        self.assertEqual(1, len(resultado))
        self.assertEqual(3, len(prompts))
        self.assertIn(r.serializar(segunda), prompts[2])
        self.assertNotIn(r.serializar(primeira), prompts[2])
        self.assertLessEqual(len(prompts[2]) + self.config['reserva_saida_caracteres'],
                             self.config['orcamento_caracteres'] + self.config['orcamento_reparo_adicional_caracteres'])

    def test_referencias_preservam_fonte_e_reconstroem_faixa_exata(self):
        texto = 'Polícia Civil publica 2026. ' + 'Trecho com espaços e {}. ' * 160 + 'Decisão final.'
        c = candidato(texto=texto)
        reg, spans = r.preparar_referencias(r.dados_modelo(c, self.config), c)
        self.assertEqual(texto, ''.join(t['texto'] for t in reg['trechos_fonte']))
        item = analise_modelo(reg, resumo='Polícia Civil publica 2026.')
        resolvido = json.loads(r.resolver_referencias(r.serializar([item]), [c], {c['id']: spans}))[0]
        self.assertEqual(texto, resolvido['evidencia'])
        self.validar([resolvido], [c])
        item.update(fonte_inicio=2, fonte_fim=2)
        resolvido = json.loads(r.resolver_referencias(r.serializar([item]), [c], {c['id']: spans}))[0]
        self.assertEqual(texto[spans[1][0]:spans[1][1]], resolvido['evidencia'])
        with self.assertRaisesRegex(r.ErroRelatorio, '2026'):
            self.validar([resolvido], [c])

    def test_referencias_invalidas_e_evidencia_injetada_bloqueadas(self):
        c = candidato()
        reg, spans = r.preparar_referencias(r.dados_modelo(c, self.config), c)
        item = analise_modelo(reg)
        for mudanca in ({'fonte_inicio': 0}, {'fonte_fim': 2}, {'fonte_inicio': True},
                        {'fonte_inicio': '1'}, {'id': 'outro'}, {'evidencia': 'inventada'}):
            with self.subTest(mudanca=mudanca), self.assertRaises(r.ErroRelatorio):
                r.resolver_referencias(r.serializar([item | mudanca]), [c], {c['id']: spans})

    def test_referencias_de_consolidado_apontam_para_original_sem_juncao_artificial(self):
        c = candidato(texto='Polícia Civil inicia. Contexto intermediário. Decisão final.')
        reg = r.dados_modelo(c, self.config) | {'trechos_literais': ['Polícia Civil inicia.', 'Decisão final.']}
        reg, spans = r.preparar_referencias(reg, c)
        item = analise_modelo(reg, resumo='Polícia Civil inicia.')
        resolvido = json.loads(r.resolver_referencias(r.serializar([item]), [c], {c['id']: spans}))[0]
        self.assertEqual(c['texto_integral'], resolvido['evidencia'])
        self.assertNotIn('\n\n', resolvido['evidencia'])

    def test_reparo_recebe_resposta_rejeitada_integral_e_tem_teto(self):
        c = candidato()
        invalida = r.serializar([analise_modelo(c, resumo='Polícia Civil amplia 999 DDMs.')])
        chamadas = []

        def gerar(prompt, **kwargs):
            chamadas.append(prompt)
            return invalida if len(chamadas) == 1 else r.serializar([analise_modelo(c)])

        self.assertEqual(1, len(r.analisar_candidatos([c], self.template, gerar, self.config)))
        self.assertIn(r.serializar(invalida), chamadas[1])
        self.assertIn('999', chamadas[1])
        self.assertEqual(2, len(chamadas))
        config = self.config | {'orcamento_caracteres': 20, 'reserva_saida_caracteres': 1,
                                'orcamento_reparo_adicional_caracteres': 10}
        chamadas.clear()
        with self.assertRaisesRegex(r.ErroRelatorio, 'Orçamento excedido'):
            r.chamar_validando(gerar, 'curto', lambda _: (_ for _ in ()).throw(r.ErroRelatorio('inválida')), config)
        self.assertEqual(1, len(chamadas))

    def test_ids_invalidos_campos_urls_tipos_e_evidencias(self):
        c = candidato()
        invalidos = [[], [analise(c), analise(c)], [analise(c, id='outro')],
                     [analise(c, incluir=1)], [analise(c, evidencia='invenção')],
                     [analise(c, resumo='Polícia Civil nomeia 900 policiais.')],
                     [analise(c, url='https://doe.sp.gov.br')], [analise(c, editoria='inexistente')],
                     [analise(c, corporacao='Polícia Civil')], [analise(c, corporacao='PM')],
                     [analise(c, resumo='https://malicioso.example')], [analise(c, tipo_agrupamento='outro')],
                     [analise(c, impacto=123)], [analise(c, resumo='x' * 451)]]
        for itens in invalidos:
            with self.subTest(itens=itens), self.assertRaises(r.ErroRelatorio):
                self.validar(itens, [c])

    def test_diagnostico_lote_informa_multiplos_itens_sem_aceitar_parcial(self):
        cs = [candidato('um'), candidato('dois')]
        itens = [analise(cs[0], evidencia='trecho inventado'),
                 analise(cs[1], resumo='x' * 451)]
        with self.assertRaises(r.ErroRelatorio) as erro:
            self.validar(itens, cs)
        self.assertIn('um:', str(erro.exception))
        self.assertIn('dois:', str(erro.exception))
        self.assertIn('2 itens inválidos', str(erro.exception))

    def test_estagio_pl_nao_vira_lei(self):
        c = candidato(texto="Projeto de Lei 884/2026 sobre segurança pública segue em tramitação.")
        self.validar([analise(c)], [c])
        for resumo in ('Lei 884/2026 aprovada.', 'Projeto de Lei 884/2026 entra em vigor.'):
            with self.assertRaises(r.ErroRelatorio):
                self.validar([analise(c, resumo=resumo)], [c])

    def test_resultados_disciplinares_sem_culpa_inferida(self):
        for evidencia, tipo in [('Polícia Civil pede expulsão.', 'expulsao'),
                                 ('Polícia Civil propõe absolvição.', 'absolvicao')]:
            c = candidato(texto=evidencia)
            with self.assertRaises(r.ErroRelatorio):
                self.validar([analise(c, tipo_agrupamento=tipo)], [c])
        c = candidato(texto='Polícia Civil registra investigação em curso.')
        with self.assertRaises(r.ErroRelatorio):
            self.validar([analise(c, resumo='Polícia Civil registra condenação.')], [c])

    def test_absolvendo_de_eventual_responsabilidade_e_decisao_expressa(self):
        c = candidato(texto='Polícia Civil: JULGO IMPROCEDENTES as acusações, ABSOLVENDO-O da eventual responsabilidade administrativa decorrente do fato.')
        self.validar([analise(c, tipo_agrupamento='absolvicao')], [c])
        for texto in ('Polícia Civil analisa eventual absolvição.',
                      'Polícia Civil analisa possível futura absolvição.',
                      'Polícia Civil não absolve o servidor.'):
            c = candidato(texto=texto)
            with self.assertRaisesRegex(r.ErroRelatorio, 'Resultado disciplinar'):
                self.validar([analise(c, tipo_agrupamento='absolvicao')], [c])

    def test_dois_editais_um_processo_fontes_preservadas(self):
        cs, itens = fixture_editorial()
        b = r.montar_boletim(cs, itens, '2026-10-22', self.config)
        grupo = b['secoes']['processos'][0]
        self.assertEqual(1, grupo['quantidade'])
        self.assertEqual(['3', '4'], grupo['ids_membros'])
        self.assertEqual(2, len(grupo['fontes']))
        self.assertIn('processos', grupo['unidade_contagem'])
        self.assertEqual(3, len(b['secoes']['processos']))
        self.assertEqual('atos de expulsão', b['secoes']['processos'][1]['unidade_contagem'])
        self.assertEqual('processos com absolvição', b['secoes']['processos'][2]['unidade_contagem'])

    def test_sem_identificador_conta_publicacoes_nao_links(self):
        cs = [candidato(str(i), 'Polícia Civil movimenta procedimento disciplinar.') for i in range(2)]
        itens = [analise(c, tipo_agrupamento='movimentacao_processual') for c in cs]
        grupo = r.montar_boletim(cs, itens, '2026-10-22', self.config)['secoes']['processos'][0]
        self.assertEqual(2, grupo['quantidade'])
        self.assertEqual('publicações sobre movimentações processuais', grupo['unidade_contagem'])
        self.assertEqual(1, len(r.destinos(grupo['fontes'], self.config)))

    def test_rotina_de_pessoal_e_contrato_nao_viram_contagem_disciplinar(self):
        for texto in ('Polícia Civil concede aposentadoria voluntária.',
                      'Polícia Civil autoriza licença de servidor.',
                      'Polícia Civil afasta investigador do exercício de seu cargo.',
                      'Polícia Civil adjudica processo administrativo para compra de material.'):
            c = candidato(texto=texto)
            saida = self.validar([analise(c, tipo_agrupamento='movimentacao_processual')], [c])
            self.assertIsNone(saida[0]['tipo_agrupamento'])
            self.assertEqual(texto, saida[0]['resumo'])
            self.assertEqual([], r.montar_boletim([c], saida, c['data_edicao'], self.config)['secoes']['processos'])
            self.validar([analise(c, incluir=False, resumo='', tipo_agrupamento=None)], [c])

    def test_processo_policial_e_anulacao_sem_inferir_absolvicao(self):
        c = candidato(texto='Polícia Militar registra prisão em flagrante e posterior liberdade provisória.')
        self.validar([analise(c, corporacao='PM', tipo_agrupamento='movimentacao_processual')], [c])
        c = candidato(texto='Polícia Militar intima defensor para oitiva em Conselho de Justificação.')
        self.validar([analise(c, corporacao='PM', tipo_agrupamento='movimentacao_processual')], [c])

    def test_pae_policial_com_defesa_sem_confundir_programa_administrativo(self):
        c = candidato(texto='Polícia Militar notifica defensor sobre defesa prévia no PAE.')
        self.validar([analise(c, corporacao='PM', tipo_agrupamento='movimentacao_processual')], [c])
        c = candidato(texto='Polícia Militar abre inscrições para programa PAE.')
        self.assertIsNone(self.validar([analise(c, corporacao='PM', tipo_agrupamento='movimentacao_processual')], [c])[0]['tipo_agrupamento'])
        c = candidato(texto='Polícia Militar acolheu pedido de reconsideração para anular a punição disciplinar.')
        with self.assertRaisesRegex(r.ErroRelatorio, 'não equipare'):
            self.validar([analise(c, corporacao='PM', tipo_agrupamento='absolvicao')], [c])
        self.validar([analise(c, corporacao='PM', tipo_agrupamento='movimentacao_processual')], [c])

    def test_normalizar_agrupamento_nao_libera_corporacao_invalida(self):
        c = candidato(texto='Secretaria da Segurança Pública concede aposentadoria voluntária.')
        c.update(orgao='Gestão', setor='Benefícios')
        with self.assertRaises(r.ErroRelatorio) as erro:
            self.validar([analise(c, corporacao='PTC', tipo_agrupamento='movimentacao_processual')], [c])
        self.assertIn('Corporação sem evidência', str(erro.exception))

    def test_topo_unico_teto_sem_descartar_e_impacto_apenas_topo(self):
        from fixtures_complementar import risco_documentado
        cs = [candidato(str(i)) for i in range(8)]
        itens = [analise(c, prioridade='sensivel' if i < 4 else 'destaque',
                         impacto='A ampliação pode ampliar o atendimento local.') for i, c in enumerate(cs)]
        for c,a in zip(cs[:4],itens[:4]): risco_documentado(c,a)
        b = r.montar_boletim(cs, itens, '2026-10-22', self.config)
        self.assertEqual(3, len(b['secoes']['sensiveis']))
        self.assertEqual(3, len(b['secoes']['destaques']))
        self.assertEqual(2, len(b['secoes']['policia_civil']))
        todos = [item for secao in b['secoes'].values() for item in secao]
        self.assertEqual(8, len({i for item in todos for i in item['ids_membros']}))
        self.assertTrue(all(item['impacto'] is None for item in b['secoes']['policia_civil']))

    def test_processo_no_topo_nao_conta_novamente(self):
        from fixtures_complementar import risco_documentado
        cs, itens = fixture_editorial()
        cs, itens = cs[3:5], itens[3:5]
        itens[0]['prioridade'] = 'sensivel'
        risco_documentado(cs[0],itens[0])
        b = r.montar_boletim(cs, itens, '2026-10-22', self.config)
        self.assertFalse(b['secoes']['processos'])
        self.assertEqual(['3','4'], b['secoes']['sensiveis'][0]['ids_membros'])
        self.assertEqual(['3'], b['ids_processuais_no_topo'])

    def test_excedente_sensivel_disciplinar_preserva_resumo_na_origem(self):
        from fixtures_complementar import risco_documentado
        cs = [candidato(str(i), f'Polícia Civil registra movimentação disciplinar no processo {i}/2026.')
              for i in range(4)]
        itens = [analise(c, prioridade='sensivel', tipo_agrupamento='movimentacao_processual',
                         numero_processo=f'{i}/2026') for i, c in enumerate(cs)]
        for c,a in zip(cs,itens): risco_documentado(c,a)
        b = r.montar_boletim(cs, itens, '2026-10-22', self.config)
        self.assertEqual(3, len(b['secoes']['sensiveis']))
        self.assertEqual(itens[3]['resumo'], b['secoes']['policia_civil'][0]['resumo'])
        self.assertFalse(b['secoes']['processos'])

    def test_identificador_alfanumerico_inventado_no_resumo_bloqueado(self):
        c = candidato(texto='Polícia Militar convoca no IPM 13BPMI-012/095/26.')
        with self.assertRaises(r.ErroRelatorio):
            self.validar([analise(c, resumo='Convocação no IPM 99BPMI-012/095/26.')], [c])

    def test_numeros_alfanumericos_ignoram_caixa_mas_nao_digitos(self):
        c = candidato(texto='Polícia Civil atende na RUA ITÁLIA, 189/RUA SUÍÇA, 245.')
        self.validar([analise(c, resumo='Polícia Civil atende na Rua Itália, 189/Rua Suíça, 245.')], [c])
        with self.assertRaises(r.ErroRelatorio):
            self.validar([analise(c, resumo='Polícia Civil atende no endereço 198/Rua Suíça.')], [c])

    def test_quantidade_com_zero_inicial_sem_relaxar_processo(self):
        c = candidato(texto='Polícia Civil firma convênio por 05 anos no processo 001/2026.')
        self.validar([analise(c, resumo='Polícia Civil firma convênio por 5 anos.',
                             numero_processo='001/2026')], [c])
        with self.assertRaises(r.ErroRelatorio):
            self.validar([analise(c, resumo='Polícia Civil firma convênio por 6 anos.')], [c])
        self.assertIsNone(self.validar([analise(c, numero_processo='1/2026')], [c])[0]['numero_processo'])
        with self.assertRaisesRegex(r.ErroRelatorio, 'motivo_editorial'):
            self.validar([analise(c, motivo_editorial='')], [c])

    def test_grafia_horas_exige_contexto_e_valor_iguais(self):
        for fonte, resumo in [('24h', '24 horas'), ('24 horas', '24h')]:
            c = candidato(texto=f'Polícia Civil mantém atendimento {fonte}.')
            self.validar([analise(c, resumo=f'Polícia Civil mantém atendimento {resumo}.')], [c])
        c = candidato(texto='Polícia Civil atende 24h.')
        for errado in ('12 horas', '24 unidades'):
            with self.assertRaisesRegex(r.ErroRelatorio, 'Números sem evidência'):
                self.validar([analise(c, resumo=errado)], [c])

    def test_ordinal_alternativo_preserva_numero_e_identificadores(self):
        c = candidato(texto='Polícia Militar equipa o 33° Batalhão.')
        self.validar([analise(c, resumo='Polícia Militar equipa o 33º Batalhão.', corporacao='PM')], [c])
        with self.assertRaises(r.ErroRelatorio):
            self.validar([analise(c, resumo='Polícia Militar equipa o 34º Batalhão.')], [c])
        self.assertNotEqual(r.numeros('33ºBPM'), r.numeros('33BPM'))

    def test_citacao_lei_abreviada_exige_mesmo_numero_ano_e_contexto(self):
        c = candidato(texto='Polícia Civil atende conforme a Lei Federal nº 14.541, de 3 de abril de 2023.')
        self.validar([analise(c, resumo='Polícia Civil atende conforme a Lei Federal nº 14.541/2023.')], [c])
        for citacao in ('Lei Federal nº 14.541/2024', 'Lei Federal nº 14.542/2023', 'processo 14.541/2023'):
            with self.assertRaises(r.ErroRelatorio):
                self.validar([analise(c, resumo='Polícia Civil atende conforme ' + citacao)], [c])

    def test_ddm_com_nome_completo_comprova_pc(self):
        c = candidato(texto='Projeto prevê encaminhamento à Delegacia de Defesa da Mulher.')
        c.update(orgao='Expediente', setor='Pareceres')
        self.validar([analise(c, corporacao='PC')], [c])
        with self.assertRaises(r.ErroRelatorio):
            self.validar([analise(c, corporacao='PM')], [c])

    def test_pae_exoneratorio_com_alegacoes_finais_e_movimentacao(self):
        c = candidato(texto='Polícia Militar intima defesa para alegações finais no Processo Administrativo Exoneratório (PAE) DP-033/423/26.')
        a = analise(c, corporacao='PM', editoria='policia_militar',
                    tipo_agrupamento='movimentacao_processual', numero_processo='DP-033/423/26')
        self.validar([a], [c])
        with self.assertRaises(r.ErroRelatorio):
            self.validar([a | {'tipo_agrupamento': 'expulsao'}], [c])

    def test_caderno_legislativo_prevalece_sobre_editoria_do_modelo(self):
        c = candidato(texto='Deputada indica recursos para viaturas da Polícia Militar.')
        c['fontes'][0]['caderno'] = 'Legislativo – Atos Legislativos e Parlamentares da Assembleia'
        a = analise(c, corporacao='PM', editoria='policia_militar')
        b = r.montar_boletim([c], [a], '2026-10-22', self.config)
        self.assertEqual(len(b['secoes']['outros_orgaos_poderes']), 1)
        self.assertEqual(b['secoes']['policia_militar'], [])
        a['prioridade'] = 'sensivel'
        b = r.montar_boletim([c], [a], '2026-10-22', self.config)
        self.assertEqual(len(b['secoes']['sensiveis']), 0)
        self.assertEqual(len(b['secoes']['outros_orgaos_poderes']), 1)

    def test_orgao_mp_prevalece_mas_mencao_no_objeto_nao_muda_origem(self):
        c = candidato(texto='Ministério Público examina convênio da Secretaria de Segurança Pública.')
        c['orgao'] = 'MINISTÉRIO PÚBLICO'
        a = analise(c, corporacao='SSP', editoria='ssp_gabinete')
        b = r.montar_boletim([c], [a], '2026-10-22', self.config)
        self.assertEqual(len(b['secoes']['outros_orgaos_poderes']), 1)
        c['orgao'] = 'Secretaria de Segurança Pública'
        b = r.montar_boletim([c], [a], '2026-10-22', self.config)
        self.assertEqual(len(b['secoes']['ssp_gabinete']), 1)

    def test_sigla_empresarial_nao_prova_vinculo_com_ssp(self):
        c = candidato(texto='Empresa Arquitetura SSP pede remembramento de imóvel.')
        c.update(orgao='Secretaria da Cultura', setor='Conselho')
        with self.assertRaisesRegex(r.ErroRelatorio, 'sigla empresarial'):
            self.validar([analise(c, corporacao='SSP', editoria='ssp_gabinete')], [c])
        self.validar([analise(c, incluir=False, resumo='', corporacao=None,
                             editoria='outros_orgaos_poderes')], [c])

    def test_corporacao_pm_comprovada_por_unidade_no_setor(self):
        c = candidato(texto='Aquisição de kit de treinamento não letal ao GATE.')
        c.update(orgao='EDITAIS', setor='COMANDO DE POLICIAMENTO DE CHOQUE')
        self.validar([analise(c, corporacao='PM', editoria='policia_militar')], [c])
        c['setor'] = 'SECRETARIA DA EDUCAÇÃO'
        with self.assertRaises(r.ErroRelatorio):
            self.validar([analise(c, corporacao='PM', editoria='policia_militar')], [c])

    def test_corporacao_por_designacao_dos_profissionais(self):
        for corp, designacao in [('PM', 'policiais militares'), ('PM', 'policial militar'),
                                  ('PC', 'policiais civis'), ('PC', 'policial civil')]:
            c = candidato(texto=f'Convênio para atuação de {designacao}.')
            c.update(orgao='Negócios públicos', setor='Gabinete')
            self.validar([analise(c, corporacao=corp)], [c])
            with self.assertRaises(r.ErroRelatorio):
                self.validar([analise(c, corporacao='PC' if corp == 'PM' else 'PM')], [c])

    def test_carreiras_cientificas_com_vinculo_ssp(self):
        for cargo in ('Perito Criminal', 'Peritos Criminais', 'Desenhista Técnico Pericial',
                      'Médico-Legista', 'Auxiliar de Necropsia'):
            c = candidato(texto=f'A Secretaria da Segurança Pública publicou ato sobre {cargo}.')
            c.update(orgao='Gestão', setor='Benefícios')
            self.validar([analise(c, corporacao='PTC')], [c])
            c['texto_integral'] = c['texto_integral'].replace('Secretaria da Segurança Pública', 'Secretaria da Saúde')
            with self.assertRaises(r.ErroRelatorio):
                self.validar([analise(c, corporacao='PTC')], [c])

    def test_unidades_e_carreiras_pc_com_vinculo_ssp(self):
        for nome in ('Delegacia Geral de Polícia', 'Academia de Polícia', 'Escrivã de Polícia',
                     'Escrivães de Polícia', 'Investigador de Polícia', 'Delegado de Polícia',
                     'Delegado Seccional de Polícia', 'Delegado Divisionário de Polícia'):
            c = candidato(texto=f'A Secretaria da Segurança Pública publicou ato sobre {nome}.')
            c.update(orgao='Gestão', setor='Pessoal')
            self.validar([analise(c, corporacao='PC')], [c])
        for nome in ('Delegado de Polícia Federal', 'Academia de Polícia Federal'):
            c = candidato(texto=f'A Secretaria da Segurança Pública recebeu visita de {nome}.')
            c.update(orgao='Gestão', setor='Pessoal')
            with self.assertRaises(r.ErroRelatorio):
                self.validar([analise(c, corporacao='PC')], [c])

    def test_unidades_oficiais_na_hierarquia_sem_associar_pericia_medica_generica(self):
        for corp, setor in [('PC', 'DELEGACIA SECCIONAL DE POLÍCIA DE CATANDUVA'),
                            ('PC', 'DEPARTAMENTO ESTADUAL DE INVESTIGAÇÕES CRIMINAIS'),
                            ('PC', 'DEPARTAMENTO DE POLÍCIA JUDICIÁRIA DA CAPITAL'),
                            ('PM', 'COMANDO DE POLICIAMENTO RODOVIÁRIO'),
                            ('PM', 'CENTRO DE MOTOMECANIZAÇÃO'),
                            ('PTC', 'INSTITUTO DE CRIMINALÍSTICA'),
                            ('PTC', 'NÚCLEO DE PERÍCIAS MÉDICO-LEGAIS DE ARARAQUARA')]:
            c = candidato(texto='Aquisição de equipamento para a unidade.')
            c.update(orgao='Negócios públicos', setor=setor)
            self.validar([analise(c, corporacao=corp)], [c])
            c['setor'] = 'DIRETORIA DE PERÍCIAS MÉDICAS DO ESTADO'
            with self.assertRaises(r.ErroRelatorio):
                self.validar([analise(c, corporacao=corp)], [c])

    def test_processo_preserva_diferencas_de_ano_e_corporacao(self):
        base = {'numero_processo': '001/2026', 'corporacao': 'PC'}
        self.assertNotEqual(r.chave_processo(base), r.chave_processo(base | {'numero_processo': '001/2025'}))
        self.assertNotEqual(r.chave_processo(base), r.chave_processo(base | {'corporacao': 'PM'}))
        self.assertNotEqual(r.chave_processo(base), r.chave_processo(base | {'numero_processo': '1/2026'}))

    def test_processo_com_prefixo_do_sistema_sei(self):
        numero = '057.00201181/2026-63'
        self.assertTrue(r.processo_presente(numero, 'Processo SEI-' + numero + ';'))
        self.assertTrue(r.processo_presente(numero, 'Processo SEI - ' + numero + ';'))
        self.assertFalse(r.processo_presente(numero, 'Processo OUTRO-' + numero + ';'))
        self.assertFalse(r.processo_presente(numero, 'Processo SEI-1057.00201181/2026-63;'))
        self.assertFalse(r.processo_presente(numero, 'Processo SEI-057.00201181/2025-63;'))

    def test_projeto_excluido_nao_exige_resumo_de_projeto(self):
        c = candidato(texto='Projeto de lei sobre tema sem interesse para o boletim.')
        self.validar([analise(c, incluir=False, resumo='', corporacao=None)], [c])
        with self.assertRaises(r.ErroRelatorio):
            self.validar([analise(c, resumo='Lei sancionada.', corporacao=None)], [c])

    def test_numero_da_unidade_no_cabecalho_original(self):
        c = candidato(texto='Polícia Militar notifica defesa para audiência.')
        c.update(orgao='Editais', setor='COMANDO DE POLICIAMENTO DO INTERIOR 7')
        self.validar([analise(c, corporacao='PM', resumo='O CPI 7 notifica a defesa para audiência.')], [c])
        with self.assertRaises(r.ErroRelatorio):
            self.validar([analise(c, corporacao='PM', resumo='O CPI 8 notifica a defesa para audiência.')], [c])

    def test_data_abreviada_sem_inventar_ano_ou_aceitar_fragmento_de_processo(self):
        for ano in ('2026', '202'):
            c = candidato(texto=f'Polícia Civil realizará prova no dia 24/11/{ano}.')
            self.validar([analise(c, resumo='Polícia Civil realizará prova em 24/11.')], [c])
            for resumo in ('Prova em 25/11.', 'Prova em 24/11/2027.', 'Processo 24/11.'):
                with self.assertRaises(r.ErroRelatorio):
                    self.validar([analise(c, resumo=resumo)], [c])
        c = candidato(texto='Polícia Civil publicou processo 24/11/2026.')
        with self.assertRaises(r.ErroRelatorio):
            self.validar([analise(c, resumo='Prova em 24/11.')], [c])

    def test_delegacia_local_em_convenio_ssp_sem_confundir_federal(self):
        c = candidato(texto='Secretaria da Segurança Pública firma convênio para cessão de funcionário à Delegacia de Polícia local.')
        c.update(orgao='Negócios públicos', setor='Diretoria técnico-policial')
        self.validar([analise(c, corporacao='PC')], [c])
        c['texto_integral'] = c['texto_integral'].replace('Polícia local', 'Polícia Federal')
        with self.assertRaises(r.ErroRelatorio):
            self.validar([analise(c, corporacao='PC')], [c])

    def test_processo_com_ordinal_normaliza_ambos_os_lados(self):
        numero = '7ºBPM/I-17/014.3/26'
        c = candidato(texto=f'Polícia Militar notifica no Inquérito Policial Militar nº {numero}.')
        self.validar([analise(c, corporacao='PM', numero_processo=numero,
                             tipo_agrupamento='movimentacao_processual')], [c])
        for outro in ('7ºBPM/I-17/014.3/2', '7ºBPM/I-17/014.3/25', '7ºBPM/I-17/14.3/26'):
            self.assertFalse(r.processo_presente(outro, c['texto_integral']))

    def test_proveniencia_deduplicacao_textual_id_estavel(self):
        origens = {r.caminho_origem('a.pdf'): {'url_pdf': 'https://doe.sp.gov.br/a.pdf', 'caderno': 'Pessoal'},
                   r.caminho_origem('b.pdf'): {'url_pdf': 'https://doe.sp.gov.br/b.pdf', 'caderno': 'Gestão'}}
        base = {'Texto': 'Texto igual', 'Nome_decisao': 'Portaria', 'ÓRGÃO': 'SSP', '_pagina_inicio': 2,
                '_pagina_fim': 3, '_pdf_path': 'a.pdf'}
        cs = r.registrar_candidatos([base, base | {'_pdf_path': 'b.pdf'}], origens, '2026-10-22')
        self.assertEqual(2, len(cs))
        self.assertEqual(1, len(cs[0]['fontes']))
        self.assertEqual(cs[0]['id'], r.registrar_candidatos([base], origens, '2026-10-22')[0]['id'])
        self.assertNotEqual(cs[0]['id'], r.registrar_candidatos([base], origens, '2026-10-23')[0]['id'])
        variantes = r.registrar_candidatos([base, base | {'Texto': 'Texto  igual'}], origens, '2026-10-22')
        self.assertEqual(1, len(variantes))

    def test_links_restritos_fallback_sem_guid(self):
        for url in ('file:///c:/tmp.pdf', 'https://doe.sp.gov.br.evil.test/a', 'javascript:alert(1)',
                    'https://evil@doe.sp.gov.br/a', 'https://doe.sp.gov.br:bad/a',
                    'https://doe.sp.gov.br/a\nX', 'https://onedrive.live.com/a'):
            with self.subTest(url=url), self.assertRaises(r.ErroRelatorio):
                r.validar_url(url, self.config)
        self.assertEqual([('https://doe.sp.gov.br/edicao.pdf', 'PDF do caderno')],
                         r.destinos(candidato(pagina=None)['fontes'], self.config))
        with self.assertRaises(r.ErroRelatorio):
            r.destinos([], self.config)

    def test_boletim_vazio_so_apos_cobertura_valida(self):
        c = candidato()
        b = r.montar_boletim([c], [analise(c, incluir=False, resumo='')], '2026-10-22', self.config)
        texto, html = r.renderizar(b, self.config)
        self.assertEqual(r.VAZIO, texto)
        self.assertNotIn('<h1>', html)
        with self.assertRaises(r.ErroRelatorio):
            r.montar_boletim([c], [], '2026-10-22', self.config)
        with self.assertRaises(r.ErroRelatorio):
            r.analisar_candidatos([], self.template, lambda _: '[]', self.config)
        with self.assertRaises(r.ErroRelatorio):
            r.montar_boletim([], [], '2026-10-22', self.config)

    def test_url_assinada_expirada_ou_malformada(self):
        for query in ('Expires=1', 'se=2020-01-01T00%3A00%3A00Z', 'Expires=abc',
                      'X-Amz-Date=20200101T000000Z&X-Amz-Expires=60'):
            with self.subTest(query=query), self.assertRaises(r.ErroRelatorio):
                r.validar_url('https://doe.sp.gov.br/a.pdf?' + query, self.config)

    def test_monitoramento_sem_sobrenome_ou_processo_parcial(self):
        self.config['casos_monitorados'] = [{'id': 'm1', 'nome_completo': 'João da Silva',
            'aliases': ['Silva'], 'numero_processo': '123/2026', 'corporacao': 'PC',
            'motivo_editorial': 'Caso acompanhado'}]
        for texto in ('Investigação de Silva.', 'Processo 9123/2026.', 'Processo 123/20260.'):
            self.assertFalse(r.casos_do_candidato(candidato(texto=texto), self.config))
        for texto in ('Investigação de João da Silva.', 'Processo 123/2026.'):
            self.assertEqual(1, len(r.casos_do_candidato(candidato(texto=texto), self.config)))

    def test_filtro_preservado_nao_exclui_captura_por_rotina(self):
        regras = carregar_regras(RAIZ / 'regras_ssp.csv')
        for texto in ('Compra de papel de escritório', 'Expansão de DDM', 'Manutenção de helicópteros'):
            self.assertTrue(selecionar_publicacao({'ÓRGÃO': 'Secretaria da Segurança Pública', 'Texto': texto}, regras)['passou'])

    def test_fixture_editorial_e_paridade_de_fontes(self):
        cs, itens = fixture_editorial()
        texto, html = r.renderizar(r.montar_boletim(cs, itens, '2026-10-22', self.config), self.config)
        self.assertNotIn('papel de escritório', texto)
        for fato in ('amplia DDM', 'helicópteros', 'Projeto de Lei', 'IFSP'):
            self.assertIn(fato, texto)
            self.assertIn(fato, html)
        for pagina in range(3, 11):
            self.assertIn(f'#page={pagina}', texto)
            self.assertIn(f'#page={pagina}', html)


if __name__ == '__main__':
    unittest.main()
