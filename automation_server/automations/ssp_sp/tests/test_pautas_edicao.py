import unittest

import relatorio_ssp as r
from test_relatorio import candidato, analise
from fixtures_complementar import risco_documentado


class PautasEdicaoTests(unittest.TestCase):
    def montar(self, cs, aa):
        return r.montar_boletim(cs, aa, cs[0]['data_edicao'], r.carregar_config())

    def test_residual_depois_da_reserva_do_processo(self):
        for id_c in ('3/2026', None):
            numeros = ['1/2026','1/2026','2/2026',id_c]
            cs = [candidato(str(i), 'Polícia Civil publica ato disciplinar '+(n or '')+'.', 5 if i<2 else 6)
                  for i,n in enumerate(numeros)]
            aa = [analise(c, tipo_agrupamento='movimentacao_processual',numero_processo=n)
                  for c,n in zip(cs,numeros)]
            risco_documentado(cs[0],aa[0])
            b=self.montar(cs,aa)
            self.assertEqual({'0','1'},set(b['secoes']['sensiveis'][0]['ids_membros']))
            residual,=b['secoes']['processos']
            self.assertEqual({'2','3'},set(residual['ids_membros']))
            self.assertEqual(2,residual['quantidade'])
            self.assertIn('processos' if id_c else 'publicações',residual['unidade_contagem'])
            self.assertEqual(1,len(r.destinos(residual['fontes'],r.carregar_config())))

    def test_dois_fatos_distintos_na_mesma_publicacao(self):
        um='Polícia Civil abre uma delegacia.'
        dois='Polícia Civil altera o horário do plantão.'
        c=candidato('ato',um+' '+dois)
        a=analise(c,resumo=um,evidencia=um)
        a['fatos_adicionais']=[analise(c,resumo=dois,evidencia=dois)]
        b=self.montar([c],[a])
        pautas=b['secoes']['policia_civil']
        self.assertEqual({um,dois},{p['resumo'] for p in pautas})
        self.assertEqual([['ato'],['ato']],[p['ids_publicacoes'] for p in pautas])
        self.assertEqual(2,len({linha['id'] for linha in b['rastreio']}))

    def test_ofertas_de_turmas_e_estagios_distintos(self):
        cs=[]; aa=[]
        for i,(turma,acao) in enumerate([('12','abre inscrições'),('12','abre inscrições'),
                                          ('13','abre inscrições'),('12','divulga concluintes')]):
            texto=f'Academia de Polícia {acao} para o Curso de Criminalística - Turma {turma}/2026.'
            c=candidato(str(i),texto,i+2)
            c['decisao']=acao
            if i==3: c['texto_integral']+=' Os alunos concluíram com aproveitamento.'
            cs.append(c); aa.append(analise(c))
        for ordem in (list(range(4)),[3,2,1,0]):
            b=self.montar([cs[i] for i in ordem],[aa[i] for i in ordem])
            itens=b['secoes']['policia_civil']
            self.assertEqual([['0','1'],['2']],[x['ids_membros'] for x in itens])
            self.assertFalse(b['rastreio'][-1]['incluir'])
            plain,html=r.renderizar(b,r.carregar_config())
            self.assertEqual(2,plain.count('•'))
            self.assertEqual(2,html.count('<li>'))

    def test_destaques_distintos_independentes_da_ordem(self):
        fontes=['Decisão mantém adicional durante licença de saúde aos delegados.']*3+[
            'Polícia Militar publica nomeação de seis alunos-soldados.',
            'Área em Santos é declarada de utilidade pública para desapropriação e futura base policial.']
        cs=[candidato(str(i),t,i+1) for i,t in enumerate(fontes)]
        aa=[analise(c,prioridade='destaque') for c in cs]
        for a in aa[:3]:
            a['resumo']='Decisão assegura manutenção do adicional durante licença de saúde aos delegados.'
        for cc,atos in [(cs,aa),(cs[::-1],aa[::-1])]:
            b=self.montar(cc,atos)
            self.assertEqual([['3'],['4'],['0']],[x['ids_membros'] for x in b['secoes']['destaques']])
            self.assertEqual(5,len(b['rastreio']))
