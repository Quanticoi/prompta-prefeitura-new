import copy
import json
import unittest
from test_relatorio import candidato,analise
from fixtures_complementar import avaliacao,resposta_revisao
import relatorio_ssp as r
import selecao_editorial as s


class ReferenciasRevisaoTests(unittest.TestCase):
    def test_reparo_compacta_json_sem_perder_campos_ou_exceder_teto(self):
        payload=[{'id':'um','resumo':'fato','avaliacao':{'evidencia':{'inicio':0,'fim':1}}}]
        resposta=json.dumps(payload,indent=200)
        chamadas=[]
        def gerar(prompt,**kwargs):
            chamadas.append(prompt)
            return resposta
        def validar(texto):
            if len(chamadas)==1: raise r.ErroRelatorio('corrigir campo')
            return json.loads(texto)
        config=r.carregar_config() | {'orcamento_caracteres':1000,
            'reserva_saida_caracteres':100,'orcamento_reparo_adicional_caracteres':100}
        self.assertEqual(payload,r.chamar_validando(gerar,'Fonte',validar,config,esquema={'type':'ARRAY'}))
        self.assertIn(r.serializar(payload),chamadas[1])
        self.assertLess(len(chamadas[1])+100,1100)

    def test_modelo_indica_faixa_e_codigo_recupera_fonte_sem_reescrita(self):
        c=candidato(texto='Polícia Civil amplia DDM em Campinas. Texto com espaços  preservados.')
        a=analise(c)
        def gerar(prompt,esquema):
            regs=json.JSONDecoder().raw_decode(prompt.split('REVISÃO — DADOS\n')[1])[0]
            self.assertEqual([0,1],[t['ref'] for t in regs[0]['trechos_fonte']])
            self.assertEqual('OBJECT',esquema['items']['properties']['avaliacao']['properties']['evidencia_relevancia']['type'])
            retorno=resposta_revisao(c,a)
            for campo in s.EVIDENCIAS:
                if retorno['avaliacao'][campo] is not None:
                    ref=0 if campo=='evidencia_vinculo' else 1
                    retorno['avaliacao'][campo]={'inicio':ref,'fim':ref}
            return json.dumps([retorno])
        saida=s.revisar_selecao([c],[a],gerar,r.carregar_config())[0]
        self.assertEqual(c['texto_integral'],saida['avaliacao']['evidencia_relevancia'])
        self.assertEqual(c['texto_integral'],saida['evidencia'])

    def test_referencia_invalida_nao_vira_exclusao_ou_evidencia(self):
        c=candidato();a=analise(c);_,limites=s.referencias_revisao(c,a)
        for ref in ({'inicio':True,'fim':1},{'inicio':1,'fim':999},
                    {'inicio':1,'fim':0},{'inicio':1},{'inicio':-1,'fim':1}):
            v=avaliacao(c,evidencia_relevancia=ref)
            with self.assertRaises(r.ErroRelatorio): s.recuperar_evidencias(v,limites,c)

    def test_faixa_com_cabecalho_preserva_intervalo_original(self):
        c=candidato(texto='Contexto anterior. Polícia Civil amplia DDM em Campinas.')
        a=analise(c,evidencia='Polícia Civil amplia DDM em Campinas.')
        _,limites=s.referencias_revisao(c,a)
        v=s.recuperar_evidencias(avaliacao(c,evidencia_relevancia={'inicio':0,'fim':1}),limites,c)
        from politica_editorial import texto_fonte
        self.assertEqual(texto_fonte(c),v['evidencia_relevancia'])

    def test_exclusao_documentada_nao_exige_estagio_nao_publicado(self):
        c=candidato(texto='Polícia Civil designa gestor do contrato de impressoras.')
        a=analise(c,incluir=False,resumo='',avaliacao=avaliacao(c,estagio='decidido',fundamento='sem_excecao'))
        self.assertFalse(r.validar_resposta(r.serializar([a]),[c],r.carregar_config())[0]['incluir'])
        a['avaliacao']['evidencia_relevancia']='Fato inventado'
        with self.assertRaises(r.ErroRelatorio): r.validar_resposta(r.serializar([a]),[c],r.carregar_config())

    def test_indeferimento_e_aprovacao_expressos_sao_estagios_comprovados(self):
        from politica_editorial import validar_avaliacao
        for texto,estagio in [('Polícia Civil informa que o recurso foi indeferido.','decidido'),
                              ('Conselho registra que foram deliberadas as seguintes matérias.','decidido'),
                              ('Casa Civil: APROVO a celebração de convênios para construir bases.','autorizado')]:
            c=candidato(texto=texto)
            validar_avaliacao(avaliacao(c,estagio=estagio),c)
            with self.assertRaises(r.ErroRelatorio): validar_avaliacao(avaliacao(c,estagio='cassado'),c)

    def test_centro_material_belico_e_impo_com_vinculo_explicito(self):
        c=candidato(texto='Polícia Militar. Contratante: CENTRO DE MATERIAL BÉLICO - PMESP. Objeto: Renovação de contratação de Instrumentos de Menor Potencial Ofensivo.')
        c.update(orgao='NEGÓCIOS PÚBLICOS',setor='CENTRO DE SUPRIMENTO E MANUTENÇÃO DE ARMAMENTO E MUNIÇÃO')
        a=analise(c,editoria='policia_militar',corporacao='PM',avaliacao=avaliacao(c,
            tipo_ato='aquisicao',fundamento='capacidade_operacional',
            evidencia_vinculo='Contratante: CENTRO DE MATERIAL BÉLICO - PMESP'))
        self.assertTrue(r.validar_resposta(r.serializar([a]),[c],r.carregar_config())[0]['incluir'])

    def test_referencia_de_instrumento_e_espacos_preservam_fonte(self):
        from politica_editorial import literal
        fonte='Convênio CV 01/2026 para Araraqua ra: material bélico.'
        c=candidato(texto=fonte);a=analise(c);_,limites=s.referencias_revisao(c,a)
        v=avaliacao(c,instrumentos=[{'identificador':'CV 01/2026','municipio':'Araraquara',
                                  'objeto':'material bélico','evidencia':{'inicio':1,'fim':1}}])
        saida=s.recuperar_evidencias(v,limites,c)
        self.assertEqual(fonte,saida['instrumentos'][0]['evidencia'])
        self.assertEqual('Araraqua ra',literal('Araraquara',fonte,'municipio'))
        for inventado in ('CV 02/2026','outra cidade','Convênio... material bélico'):
            with self.assertRaises(r.ErroRelatorio): literal(inventado,fonte,'instrumento')

    def test_orgao_externo_beneficiando_pm_nao_vira_pm(self):
        c=candidato(texto='Secretaria de Parcerias RESOLVE declarar área necessária à implantação da Base da Polícia Militar Rodoviária.')
        c.update(orgao='SECRETARIA DE PARCERIAS EM INVESTIMENTOS',setor='Gabinete do Secretário')
        a=analise(c,corporacao='PM',editoria='policia_militar',avaliacao=avaliacao(c,
            estagio='decidido',evidencia_vinculo=c['texto_integral']))
        saida=r.validar_resposta(r.serializar([a]),[c],r.carregar_config())[0]
        self.assertEqual('outros_orgaos_poderes',saida['editoria'])
        self.assertIsNone(saida['corporacao'])

    def test_prioridade_nao_comprovada_rebaixa_sem_apagar_fato(self):
        c=candidato(texto='Polícia Civil publica calendário de atendimento especializado.')
        a=analise(c,avaliacao=avaliacao(c,fundamento='efetivo_amplo',alcance='estadual',
            motivo_inclusao='Calendário de atendimento especializado disponível ao público.'))
        saida=r.validar_resposta(r.serializar([a]),[c],r.carregar_config())[0]
        self.assertTrue(saida['incluir'])
        self.assertEqual('normal',saida['prioridade'])
        self.assertEqual('unidade',saida['avaliacao']['alcance'])
        self.assertEqual('outro_fato_relevante',saida['avaliacao']['fundamento'])
        self.assertEqual(a['resumo'],saida['resumo'])

    def test_demanda_sem_id_de_convenio_nao_cria_total(self):
        from politica_editorial import validar_avaliacao
        c=candidato(texto='Demanda 93690: Campinas, equipamentos operacionais.')
        v=avaliacao(c,tipo_ato='convenio',instrumentos=[{'identificador':'93690',
            'municipio':'Campinas','objeto':'equipamentos operacionais','evidencia':c['texto_integral']}])
        validar_avaliacao(v,c)
        self.assertIsNone(v['instrumentos'][0]['identificador'])

    def test_vinculo_externo_comprovado_no_ato_e_emissor_no_cabecalho(self):
        c=candidato(texto='Secretaria de Parcerias autoriza implantação de uma Base da Polícia Militar.')
        c.update(orgao='SECRETARIA DE PARCERIAS EM INVESTIMENTOS',setor='Gabinete')
        a=analise(c,corporacao=None,editoria='outros_orgaos_poderes',avaliacao=avaliacao(c,
            vinculo='externo_relevante',evidencia_vinculo=c['orgao']))
        self.assertTrue(r.validar_resposta(r.serializar([a]),[c],r.carregar_config())[0]['incluir'])

    def test_reparo_informa_todos_os_ids_com_referencias_invalidas(self):
        cs=[candidato('primeiro'),candidato('segundo')];aa=[analise(c) for c in cs]
        chamadas=[]
        def gerar(prompt,**kwargs):
            chamadas.append(prompt);retornos=[]
            for c,a in zip(cs,aa):
                retorno=resposta_revisao(c,a)
                retorno['avaliacao']['evidencia_relevancia']={'inicio':1,'fim':2}
                retornos.append(retorno)
            return json.dumps(retornos)
        with self.assertRaises(r.ErroRelatorio) as erro:
            s.revisar_selecao(cs,aa,gerar,r.carregar_config())
        self.assertEqual(3,len(chamadas))
        for ident in ('primeiro','segundo'): self.assertIn('ID '+ident,str(erro.exception))
        self.assertIn('0 a 1',str(erro.exception))

    def test_rotina_excluida_nao_bloqueia_por_estagio_nao_publicado(self):
        c=candidato(texto='Polícia Civil designa gestor do contrato de impressoras.')
        a=analise(c,avaliacao=avaliacao(c,tipo_ato='designacao_gestor',estagio='homologado',fundamento='sem_excecao'))
        self.assertFalse(r.validar_resposta(r.serializar([a]),[c],r.carregar_config())[0]['incluir'])

    def test_data_de_celebracao_comprova_contrato_firmado(self):
        from politica_editorial import validar_avaliacao
        c=candidato(texto='Polícia Militar. Extrato de contrato: etilômetro. DATA DE CELEBRAÇÃO: 16 DE NOVEMBRO de 2026.')
        validar_avaliacao(avaliacao(c,estagio='firmado'),c)
        with self.assertRaises(r.ErroRelatorio): validar_avaliacao(avaliacao(c,estagio='homologado'),c)

    def test_acao_exigida_da_pm_por_orgao_externo_preserva_emissor(self):
        c=candidato(texto='Secretaria de Meio Ambiente: a Polícia Militar Ambiental deve esclarecer a sobreposição dos polígonos.')
        c.update(orgao='SECRETARIA DE MEIO AMBIENTE',setor='Fiscalização')
        a=analise(c,corporacao='PM',editoria='policia_militar',avaliacao=avaliacao(c,
            fundamento='outro_fato_relevante',estagio='em_andamento',evidencia_vinculo=c['texto_integral']))
        saida=r.validar_resposta(r.serializar([a]),[c],r.carregar_config())[0]
        self.assertEqual('outros_orgaos_poderes',saida['editoria'])
        self.assertEqual('externo_relevante',saida['avaliacao']['vinculo'])
        self.assertIsNone(saida['corporacao'])

    def test_contrato_comum_nao_publica_metadados_de_convenio(self):
        from politica_editorial import validar_avaliacao
        c=candidato(texto='Polícia Civil firma contrato. Anexo: Contrato nº CPI2 031.310.26.pdf')
        v=avaliacao(c,tipo_ato='manutencao',estagio='firmado',
            identificador_ato='Contrato nº CPI2 031.310.26',
            instrumentos=[{'identificador':'inventado','municipio':None,'objeto':'inventado','evidencia':c['texto_integral']}])
        validar_avaliacao(v,c)
        self.assertEqual([],v['instrumentos'])
        v['identificador_ato']='Contrato nº CPI2 031.310.27'
        validar_avaliacao(v,c)
        self.assertIsNone(v['identificador_ato'])

    def test_identificador_opcional_sem_prova_nao_funde_publicacoes(self):
        from politica_editorial import consolidar
        cs=[candidato(id='ato-1'),candidato(id='ato-2')]
        aa=[analise(c,avaliacao=avaliacao(c,identificador_ato='123/2026')) for c in cs]
        aa=r.validar_resposta(r.serializar(aa),cs,r.carregar_config())
        self.assertTrue(all(a['avaliacao']['identificador_ato'] is None for a in aa))
        grupos=consolidar(aa,cs)
        self.assertEqual([['ato-1'],['ato-2']],sorted(g['_ids'] for g in grupos))
        aa[0]['resumo']='Polícia Civil amplia DDM pelo ato 123/2026.'
        with self.assertRaisesRegex(r.ErroRelatorio,'Números sem evidência'):
            r.validar_resposta(r.serializar(aa),cs,r.carregar_config())

    def test_rotina_excluida_nao_depende_de_metadado_de_instituicao(self):
        c=candidato(texto='Centro de Apoio multa fornecedor por atraso na entrega de material de escritório.')
        c.update(orgao='NEGÓCIOS PÚBLICOS',setor='Centro de Apoio')
        a=analise(c,avaliacao=avaliacao(c,tipo_ato='sancao_fornecedor',estagio='decidido',fundamento='sem_excecao'))
        self.assertFalse(r.validar_resposta(r.serializar([a]),[c],r.carregar_config())[0]['incluir'])

    def test_urgencia_sem_prova_nao_promove_ranking(self):
        from politica_editorial import validar_avaliacao
        c=candidato();v=avaliacao(c,urgencia='imediata',evidencia_urgencia=c['texto_integral'])
        validar_avaliacao(v,c)
        self.assertEqual('sem_prazo',v['urgencia'])
        self.assertIsNone(v['evidencia_urgencia'])

    def test_reparo_restringe_enum_a_estagios_comprovados(self):
        c=candidato(texto='Polícia Civil informa conclusão de curso.');a=analise(c);calls=[]
        def gerar(prompt,esquema):
            calls.append(prompt)
            v=avaliacao(c,tipo_ato='curso',fundamento='capacitacao',estagio='homologado')
            if len(calls)>1:
                escolhas=esquema['items']['properties']['avaliacao']['properties']['estagio']['enum']
                self.assertNotIn('homologado',escolhas)
                self.assertIn('outro',escolhas)
                v['estagio']='outro'
            return json.dumps([resposta_revisao(c,a,avaliacao=v)])
        self.assertEqual('outro',s.revisar_selecao([c],[a],gerar,r.carregar_config())[0]['avaliacao']['estagio'])
        self.assertEqual(2,len(calls))

    def test_ato_legislativo_com_relacao_explicita_fica_em_outros(self):
        for texto in ('Requerimento: apresentar demandas do Estado de São Paulo para a área da segurança pública.',
                      'PL 865/2019: instalação de câmeras de reconhecimento facial nas estações do Metrô e da CPTM. Veto Total.'):
            c=candidato(texto=texto);c.update(orgao='EXPEDIENTE',setor='REQUERIMENTOS')
            c['fontes'][0]['caderno']='Legislativo – Atos Legislativos e Parlamentares da Assembleia'
            a=analise(c,corporacao=None,editoria='outros_orgaos_poderes',
                avaliacao=avaliacao(c,tipo_ato='outro',fundamento='outro_fato_relevante',
                    estagio='outro',vinculo='externo_relevante'))
            self.assertEqual('outros_orgaos_poderes',r.validar_resposta(r.serializar([a]),[c],r.carregar_config())[0]['editoria'])
        c['texto_integral']='PL 1/2026: denomina uma praça com o nome de um delegado.'
        a=analise(c,corporacao=None,editoria='outros_orgaos_poderes',avaliacao=avaliacao(c,
            tipo_ato='outro',fundamento='outro_fato_relevante',estagio='outro',vinculo='externo_relevante'))
        validada=r.validar_resposta(r.serializar([a]),[c],r.carregar_config())[0]
        self.assertFalse(validada['incluir'])
        self.assertIn('R09',validada['motivo_editorial'])

    def test_emissor_ptc_explicito_em_aviso_com_cabecalho_generico(self):
        c=candidato(texto='AVISO DE LICITAÇÃO - SUPERINTÊNCIA DA POLÍCIA TÉCNICO-CIENTÍFICA TORNA PÚBLICO O PREGÃO ELETRÔNICO: 180/2026 CONTRATANTE (UASG) 180216 OBJETO: aquisição de equipamento forense.')
        c.update(orgao='NEGÓCIOS PÚBLICOS',setor='DIVISÃO DE ADMINISTRAÇÃO')
        a=analise(c,corporacao='PTC',editoria='policia_tecnico_cientifica_bombeiros',
            avaliacao=avaliacao(c,tipo_ato='aquisicao',fundamento='capacidade_operacional',
                estagio='outro',evidencia_vinculo=c['texto_integral']))
        saida=r.validar_resposta(r.serializar([a]),[c],r.carregar_config())[0]
        self.assertTrue(saida['incluir'])
        self.assertEqual('policia_tecnico_cientifica_bombeiros',saida['editoria'])


if __name__=='__main__': unittest.main()
