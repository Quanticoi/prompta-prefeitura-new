import copy
import json
import unittest
from unittest.mock import patch
from fixtures_complementar import caso, corpus, avaliacao, resposta_revisao
from test_relatorio import candidato, analise
import relatorio_ssp as r


class ComplementarTests(unittest.TestCase):
    def setUp(self):
        self.config = r.carregar_config()

    def boletim(self, cs, aa):
        return r.montar_boletim(cs, aa, '2026-11-17', self.config)

    def test_T01_T06_T08_risco_rotina_e_ranking_global(self):
        cs, aa = corpus()
        aa[2].update(prioridade='sensivel', impacto='Pode acelerar investigações e melhorar a qualidade das provas.')
        b = self.boletim(cs, aa)
        self.assertEqual(['interrupcao'], b['secoes']['sensiveis'][0]['ids_membros'])
        self.assertEqual('pm-concurso', b['secoes']['destaques'][0]['ids_membros'][0])
        self.assertEqual('delegados', b['secoes']['destaques'][1]['ids_membros'][0])
        ids = [i for s in b['secoes'].values() for x in s for i in x['ids_membros']]
        self.assertEqual({'pm-concurso','pc-curso','forense','delegados','interrupcao'}, set(ids))
        self.assertEqual(len(ids),len(set(ids)))
        self.assertNotIn('Interpretação:',r.renderizar(b,self.config)[0])
        self.assertIn('Atenção:',r.renderizar(b,self.config)[0])
        self.assertNotIn('Pode acelerar',r.renderizar(b,self.config)[0])
        self.assertEqual(b,self.boletim(list(reversed(cs)),list(reversed(aa))))

    def test_T02_T22_palavras_nao_provam_risco(self):
        for texto in ('Polícia Civil autoriza contratação direta para investigação de crimes sexuais.',
                      'Polícia Civil adquire tecnologia para investigação de violência.'):
            c,a=caso('tema',texto,tipo_ato='aquisicao',fundamento='capacidade_operacional',
                     risco='irregularidade_apontada',motivo_sensibilidade='Tema delicado.',evidencia_sensibilidade=texto)
            b=self.boletim([c],[a])
            self.assertEqual([],b['secoes']['sensiveis'])
            self.assertNotIn('Pontos sensíveis',r.renderizar(b,self.config)[0])

    def test_T09_T10_notificacoes_elegiveis_consolidadas_por_estagio(self):
        cs,aa=corpus(); cs,aa=cs[-4:],aa[-4:]
        for c,a in zip(cs,aa):
            c['texto_integral']+=' A vistoria registra risco à evacuação em escola.'
            a['evidencia']=c['texto_integral']
            a['avaliacao'].update(fundamento='fiscalizacao_relevante',evidencia_relevancia='risco à evacuação em escola')
        b=self.boletim(cs,aa)
        itens=[x for s in b['secoes'].values() for x in s]
        self.assertEqual(1,len(itens)); self.assertEqual(4,itens[0]['quantidade'])
        self.assertEqual('notificações',itens[0]['unidade_contagem'])
        self.assertEqual(4,len(itens[0]['ids_publicacoes']))
        self.assertEqual(1,r.renderizar(b,self.config)[1].count('<a href='))
        cs[0]['texto_integral']+=' O estabelecimento foi interditado.'
        aa[0]['evidencia']=cs[0]['texto_integral']
        aa[0]['avaliacao'].update(tipo_ato='interdicao',estagio='interditado')
        b=self.boletim(cs,aa)
        self.assertEqual(2,len([x for s in b['secoes'].values() for x in s]))

    def test_T14_T15_instrumentos_e_municipios(self):
        registros=[dict(identificador=f'CV {i}/2026',municipio=f'Cidade {i%7}',objeto='equipar Guardas Municipais') for i in range(8)]
        fonte='SSP firma convênios. '+ ' '.join(f"{d['identificador']}: {d['municipio']}, {d['objeto']}." for d in registros)
        c,a=caso('convenios',fonte,resumo='SSP firma convênios para equipar Guardas Municipais.',tipo_ato='convenio',estagio='firmado',fundamento='capacidade_operacional')
        c['orgao']='Secretaria da Segurança Pública'; a.update(corporacao='SSP',editoria='ssp_gabinete')
        a['avaliacao'].update(evidencia_vinculo=c['orgao'],instrumentos=[d|{'evidencia':f"{d['identificador']}: {d['municipio']}, {d['objeto']}."} for d in registros])
        b=self.boletim([c],[a]); item=next(x for s in b['secoes'].values() for x in s)
        self.assertEqual((8,7),(item['quantidade_instrumentos'],item['quantidade_municipios']))
        self.assertIn('8 convênios com 7 municípios',item['resumo'])
        a['avaliacao']['instrumentos'][0]['identificador']=None
        item=next(x for s in self.boletim([c],[a])['secoes'].values() for x in s)
        self.assertIsNone(item['quantidade_instrumentos']); self.assertNotIn('8 convênios',item['resumo'])
        a['avaliacao']['instrumentos']=[]
        item=next(x for s in self.boletim([c],[a])['secoes'].values() for x in s)
        self.assertIsNone(item['quantidade_instrumentos'])
        self.assertIsNone(item['quantidade_municipios'])
        self.assertNotIn('0 municípios',item['resumo'])

    def test_T15_total_declarado_sem_instrumentos_nao_e_contagem(self):
        c,a=caso('cv','Polícia Civil firma 8 convênios com municípios para equipamento operacional.',
                 tipo_ato='convenio',estagio='firmado',fundamento='capacidade_operacional')
        item=next(x for s in self.boletim([c],[a])['secoes'].values() for x in s)
        self.assertIsNone(item['quantidade_instrumentos'])
        self.assertNotIn('8 convênios',item['resumo'])

    def test_T16_vinculo_institucional(self):
        c,a=caso('externo','FUNCAMP abre concurso de Médico Legista para a UNICAMP.',tipo_ato='concurso',fundamento='efetivo_amplo',vinculo='ausente')
        c.update(orgao='UNICAMP',setor='FUNCAMP'); a.update(corporacao=None,editoria='policia_tecnico_cientifica_bombeiros')
        a['avaliacao']['evidencia_vinculo']='UNICAMP'
        self.assertFalse(any(self.boletim([c],[a])['secoes'].values()))
        a['avaliacao']['vinculo']='institucional'
        self.assertFalse(any(self.boletim([c],[a])['secoes'].values()))

    def test_R08_municipio_nao_comprovado_nao_gera_contagem_ou_nome(self):
        c,a=caso('cv','Polícia Civil firma convênio CV 001/2026 com Campinas para equipamento operacional.',
                 tipo_ato='convenio',estagio='firmado',fundamento='capacidade_operacional')
        a['avaliacao']['instrumentos']=[{'identificador':'CV 001/2026','municipio':'Cidade Inventada',
            'objeto':'equipamento operacional','evidencia':c['texto_integral']}]
        b=self.boletim([c],[a])
        texto,_=r.renderizar(b,self.config)
        self.assertNotIn('Cidade Inventada',texto)
        itens=[i for secao in b['secoes'].values() for i in secao]
        self.assertIsNone(itens[0]['quantidade_municipios'])

    def test_R09_evidencia_estreita_nao_exclui_relacao_em_outro_trecho(self):
        c,a=caso('externo','Órgão externo publica norma. A norma destina recursos à Polícia Civil.',
                 tipo_ato='norma',fundamento='outro_fato_relevante',vinculo='externo_relevante')
        c.update(orgao='Órgão externo',setor='Conselho')
        a['avaliacao'].update(evidencia_vinculo='Órgão externo', evidencia_relevancia='Órgão externo publica norma.')
        with self.assertRaises(r.ErroRelatorio): self.boletim([c],[a])

    def test_R03_objeto_administrativo_nao_depende_do_rotulo_da_ia(self):
        c,a=caso('cadeiras','Polícia Civil contrata cadeiras giratórias para o escritório de apoio operacional.',
                 tipo_ato='aquisicao',fundamento='capacidade_operacional')
        self.assertFalse(any(self.boletim([c],[a])['secoes'].values()))
        c,a=caso('nova-unidade','Polícia Civil instala nova delegacia e adquire móveis de escritório para ampliar o atendimento.',
                 tipo_ato='aquisicao',fundamento='expansao_servico')
        self.assertTrue(any(self.boletim([c],[a])['secoes'].values()))

    def test_T17_T18_T19_estagio_e_alcance(self):
        for fonte,resumo in [
            ('Polícia Militar homologa concurso para 2.200 cargos.','Polícia Militar contrata 2.200 policiais.'),
            ('Governo autoriza concessão de imóvel à SSP para instalação de delegacia.','Governo inaugura delegacia da SSP.'),
            ('Polícia Civil reconhece adicional aos 639 delegados beneficiários da decisão judicial.','Polícia Civil concede adicional a todos os delegados.')]:
            c=candidato(texto=fonte); a=analise(c,resumo=resumo,corporacao=None)
            with self.assertRaises(r.ErroRelatorio): self.boletim([c],[a])

    def test_T23_metadados_inventados_sao_falha(self):
        c,a=caso('x','Polícia Civil amplia DDM em Campinas.')
        for campo,valor in [('evidencia_relevancia','Inventada'),('alcance','planetario')]:
            alterado=copy.deepcopy(a); alterado['avaliacao'][campo]=valor
            with self.assertRaises(r.ErroRelatorio): self.boletim([c],[alterado])
        c,a=caso('aviso','Polícia Civil publica advertência por risco à evacuação em escola em Campinas.',
                 tipo_ato='advertencia',fundamento='fiscalizacao_relevante',municipio='Cidade inexistente')
        with self.assertRaises(r.ErroRelatorio): self.boletim([c],[a])

    def test_T21_T24_consolidacao_nao_pode_perder_publicacao(self):
        c,a=caso('x','Polícia Civil amplia DDM em Campinas.')
        with patch('politica_editorial.consolidar',return_value=[]):
            with self.assertRaisesRegex(r.ErroRelatorio,'Cobertura'):
                self.boletim([c],[a])

    def test_T11_T13_memoria_calculo_processos(self):
        cs=[candidato('a','Polícia Civil intima no processo disciplinar 001/2026.'),candidato('b','Polícia Civil ouve testemunha no processo disciplinar 001/2026.')]
        aa=[analise(c,tipo_agrupamento='movimentacao_processual',numero_processo='001/2026') for c in cs]
        grupo=self.boletim(cs,aa)['secoes']['processos'][0]
        self.assertEqual(1,grupo['quantidade']);self.assertEqual(2,len(grupo['ids_publicacoes']))
        self.assertEqual(['PC|001/2026'],grupo['chaves_processos'])
        aa[1]['numero_processo']=None
        grupo=self.boletim(cs,aa)['secoes']['processos'][0]
        self.assertEqual(2,grupo['quantidade']);self.assertIn('publicações',grupo['unidade_contagem'])

    def test_T07_excecoes_legitimas_e_suporte_rotineiro(self):
        casos=[('Polícia Civil compra suprimentos de escritório.','suprimentos','sem_excecao',False),
               ('Polícia Civil adquire kits táticos para atuação operacional.','aquisicao','capacidade_operacional',True),
               ('Polícia Civil autoriza manutenção de helicópteros operacionais.','manutencao','capacidade_operacional',True),
               ('Polícia Civil publica advertência à contratada do COPOM sem impacto operacional.','sancao_fornecedor','sem_excecao',False),
               ('Polícia Civil designa gestor e amplia atendimento de nova delegacia.','designacao_gestor','expansao_servico',True),
               ('Bombeiros publicam auto de infração e multa ao IFSP por falhas de segurança.','outro','fiscalizacao_relevante',True)]
        for texto,tipo,fundamento,inclui in casos:
            c,a=caso('x',texto,tipo_ato=tipo,fundamento=fundamento)
            if texto.startswith('Bombeiros'):
                c['orgao']='Corpo de Bombeiros'; a.update(corporacao='CB',editoria='policia_tecnico_cientifica_bombeiros');a['avaliacao']['evidencia_vinculo']=c['orgao']
            with self.subTest(texto=texto):
                self.assertEqual(inclui,any(self.boletim([c],[a])['secoes'].values()))

    def test_rotina_nao_vira_aquisicao_pela_classificacao_proposta(self):
        c,a=caso('gestor','Polícia Civil designa gestor para contrato cujo objeto é aquisição de equipamento forense.',
                 tipo_ato='aquisicao',fundamento='capacidade_operacional')
        self.assertFalse(any(self.boletim([c],[a])['secoes'].values()))

    def test_instrumento_parcial_ou_estagio_inventado_falha(self):
        c,a=caso('cv','Polícia Civil firma convênio CV 001/2026 com Campinas para equipamento operacional.',
                 tipo_ato='convenio',estagio='firmado',fundamento='capacidade_operacional')
        a['avaliacao']['instrumentos']=[{'identificador':'001','municipio':'Campinas','objeto':'equipamento operacional','evidencia':c['texto_integral']}]
        with self.assertRaises(r.ErroRelatorio): self.boletim([c],[a])
        a['avaliacao'].update(instrumentos=[],estagio='cassado')
        with self.assertRaises(r.ErroRelatorio): self.boletim([c],[a])

    def test_risco_sem_evidencia_reclassifica_sem_apagar_e_sem_nota_repetida(self):
        c,a=caso('x','Polícia Civil amplia DDM em Campinas.',risco='interrupcao_servico',motivo_sensibilidade='Risco.',evidencia_sensibilidade=None)
        b=self.boletim([c],[a]);self.assertFalse(b['secoes']['sensiveis'])
        self.assertEqual(['x'],b['secoes']['destaques'][0]['ids_membros'])
        cs,aa=corpus();c,a=cs[4],aa[4];a['resumo']=c['texto_integral']
        self.assertIsNone(self.boletim([c],[a])['secoes']['sensiveis'][0]['impacto'])

    def test_deduplicacao_exige_proveniencia_e_memoria_preserva_fontes(self):
        origens={r.caminho_origem('a.pdf'):{'url_pdf':'https://doe.sp.gov.br/a.pdf','caderno':'Pessoal'}}
        linha={'Texto':'Polícia Civil intima no processo disciplinar 1/2026.','Nome_decisao':'Edital',
               'ÓRGÃO':'Polícia Civil','_pdf_path':'a.pdf','_pagina_inicio':2,'_pagina_fim':2}
        cs=r.registrar_candidatos([linha,linha.copy(),linha|{'_pagina_inicio':3,'_pagina_fim':3}],origens,'2026-11-17')
        self.assertEqual(2,len(cs))
        aa=[analise(c,tipo_agrupamento='movimentacao_processual',numero_processo='1/2026') for c in cs]
        grupo=self.boletim(cs,aa)['secoes']['processos'][0]
        self.assertEqual(1,grupo['quantidade']);self.assertEqual(2,len(grupo['ids_publicacoes']))
        self.assertEqual(2,len(r.destinos(grupo['fontes'],self.config)))


if __name__=='__main__': unittest.main()
