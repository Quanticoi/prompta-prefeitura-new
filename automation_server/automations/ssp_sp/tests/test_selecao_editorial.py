import json
import unittest
from test_relatorio import candidato, analise
from fixtures_complementar import avaliacao, resposta_revisao, risco_documentado, corpus
import relatorio_ssp as r
from selecao_editorial import revisar_selecao


class SelecaoTests(unittest.TestCase):
    def test_reparo_reenvia_so_pendentes_e_preserva_item_aprovado(self):
        cs=[candidato('aprovado'),candidato('pendente')]
        aa=[analise(c) for c in cs]; chamadas=[]
        def gerar(prompt,esquema):
            regs=json.JSONDecoder().raw_decode(prompt.split('REVISÃO — DADOS\n')[1])[0]
            chamadas.append([r['id'] for r in regs])
            if len(chamadas)==1:
                return json.dumps([resposta_revisao(cs[0],aa[0]),
                    resposta_revisao(cs[1],aa[1],resumo='Polícia Civil amplia 999 DDMs.')])
            self.assertEqual(['pendente'],esquema['items']['properties']['id']['enum'])
            self.assertNotIn('"id":"aprovado"',prompt)
            return json.dumps([resposta_revisao(cs[1],aa[1])])
        saida=revisar_selecao(cs,aa,gerar,r.carregar_config())
        self.assertEqual([['aprovado','pendente'],['pendente']],chamadas)
        self.assertEqual([a['resumo'] for a in aa],[a['resumo'] for a in saida])

    def test_rebaixamento_preserva_fatos_e_agrupa_processo_ja_individualizado(self):
        cs=[candidato('decisao','Polícia Civil publica decisão disciplinar no processo 1/2026.'),
            candidato('suspensao','Polícia Civil aplica suspensão disciplinar no processo 1/2026.')]
        aa=[analise(c,prioridade='sensivel',tipo_agrupamento='movimentacao_processual',numero_processo='1/2026') for c in cs]
        risco_documentado(cs[0],aa[0])
        aa[1]['avaliacao']=avaliacao(cs[1],tipo_ato='processual',fundamento='processual')
        saida=revisar_selecao(cs,aa,lambda p,**kw: json.dumps([resposta_revisao(c,a) for c,a in zip(cs,aa)]),r.carregar_config())
        self.assertEqual(['sensivel','normal'],[a['prioridade'] for a in saida])
        self.assertEqual([a['resumo'] for a in aa],[a['resumo'] for a in saida])
        secoes=r.montar_boletim(cs,saida,cs[0]['data_edicao'],r.carregar_config())['secoes']
        self.assertFalse(secoes['processos'])
        self.assertEqual(['decisao','suspensao'],secoes['sensiveis'][0]['ids_membros'])

    def test_impacto_exige_fato_especifico_adicional(self):
        c=candidato(texto='Polícia Civil amplia DDM em Campinas. O atendimento passa a funcionar 24 horas.')
        for impacto,esperado in [('A ampliação reforça a segurança.',None),
                                 ('Pode facilitar o acesso de trabalhadores.',None),
                                 ('O atendimento passa a funcionar 24 horas.','O atendimento passa a funcionar 24 horas.')]:
            a=analise(c,prioridade='destaque',resumo='Polícia Civil amplia DDM em Campinas.')
            retorno=resposta_revisao(c,a,impacto=impacto)
            saida=revisar_selecao([c],[a],lambda p,**kw:json.dumps([retorno]),r.carregar_config())
            self.assertEqual(esperado,saida[0]['impacto'])
            self.assertEqual(a['resumo'],saida[0]['resumo'])

    def test_exclusao_preserva_cobertura_e_motivo(self):
        cs=[candidato('rotina','Polícia Civil convoca para curso recorrente de progressão.'),candidato('operacao'),candidato('excluido','Polícia Civil compra papel.')]
        aa=[analise(c) for c in cs]; aa[2].update(incluir=False,resumo='',corporacao=None)
        def gerar(prompt,**kwargs):
            self.assertNotIn('"id":"excluido"',prompt)
            return json.dumps([resposta_revisao(cs[0],aa[0],incluir=False,resumo='',motivo_editorial='Progressão de carreira.'),resposta_revisao(cs[1],aa[1])])
        saida=revisar_selecao(cs,aa,gerar,r.carregar_config())
        self.assertEqual([False,True,False],[a['incluir'] for a in saida])
        self.assertEqual('Progressão de carreira.',saida[0]['motivo_editorial'])
        self.assertEqual(aa[1]['evidencia'],saida[1]['evidencia'])
        self.assertTrue(aa[0]['incluir'])

    def test_revisao_incompleta_tipos_ids_e_evidencia_falham(self):
        cs=[candidato('a'),candidato('b')]; a=resposta_revisao(cs[0]); b=resposta_revisao(cs[1])
        for resposta in ([],[a],[a,a],[a|{'incluir':1},b],[a|{'id':'inventado'},b],
                         [a|{'avaliacao':a['avaliacao']|{'evidencia_relevancia':'inventada'}},b],
                         [{k:v for k,v in a.items() if k!='avaliacao'},b]):
            chamadas=[]
            with self.assertRaises(r.ErroRelatorio):
                revisar_selecao(cs,[analise(c) for c in cs],lambda p,**kw:chamadas.append(p) or json.dumps(resposta),r.carregar_config())
            self.assertEqual(3,len(chamadas))

    def test_revisao_nao_descarta_procedimentos_agrupaveis(self):
        c=candidato(texto='Polícia Civil abre sindicância no processo 1/2026.')
        a=analise(c,tipo_agrupamento='movimentacao_processual',numero_processo='1/2026')
        with self.assertRaisesRegex(r.ErroRelatorio,'atos processuais'):
            revisar_selecao([c],[a],lambda p,**kw:json.dumps([resposta_revisao(c,a,incluir=False,resumo='')]),r.carregar_config())

    def test_sem_incluidos_nao_chama_modelo(self):
        c=candidato();a=analise(c,incluir=False,resumo='',corporacao=None)
        def proibido(*args,**kwargs): self.fail('Modelo não deveria ser chamado')
        self.assertEqual([a],revisar_selecao([c],[a],proibido,r.carregar_config()))

    def test_T04_T05_ranking_global_apos_lotes_em_ordem_inversa(self):
        cs,aa=corpus();cs,aa=cs[:2],aa[:2]
        por_id={c['id']:(c,a) for c,a in zip(cs,aa)}; chamadas=[]
        def gerar(prompt,**kw):
            regs=json.JSONDecoder().raw_decode(prompt.split('REVISÃO — DADOS\n')[1])[0]
            chamadas.append([c['id'] for c in regs])
            return json.dumps([resposta_revisao(*por_id[c['id']]) for c in regs])
        config=r.carregar_config()|{'max_candidatos_lote':1}
        bs=[]
        for cands,analises in [(cs,aa),(cs[::-1],aa[::-1])]:
            saida=revisar_selecao(cands,analises,gerar,config)
            bs.append(r.montar_boletim(cands,saida,'2026-11-17',config))
        self.assertEqual(4,len(chamadas));self.assertEqual(bs[0],bs[1])
        self.assertEqual('pm-concurso',bs[0]['secoes']['destaques'][0]['ids_membros'][0])

    def test_T20_reparo_de_sintese_sem_corte(self):
        c=candidato();a=analise(c);chamadas=[]
        def gerar(prompt,**kw):
            chamadas.append(prompt)
            return json.dumps([resposta_revisao(c,a,resumo='x'*451 if len(chamadas)==1 else a['resumo'])])
        saida=revisar_selecao([c],[a],gerar,r.carregar_config())
        self.assertEqual(2,len(chamadas));self.assertEqual(a['resumo'],saida[0]['resumo'])


if __name__=='__main__': unittest.main()
