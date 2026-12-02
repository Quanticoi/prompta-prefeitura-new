"""Amostras oficiais opcionais: testes não fazem download nem chamam IA/SMTP."""
from pathlib import Path
import unittest
from gerar_previa_complementar import carregar_amostra, executar, REAIS
import relatorio_ssp as r

PASTA=Path(__file__).resolve().parents[1]/'dev/desempenho/recuperacao/20261117'


@unittest.skipUnless((PASTA/'candidatos.json').exists(),'Corpus oficial local não disponível')
class AmostraOficialTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cs,cls.aa=carregar_amostra(PASTA)
        cls.saida,cls.boletim=executar(cls.cs,cls.aa)

    def test_ranking_alcance_e_fontes_originais(self):
        topo=self.boletim['secoes']['destaques']
        self.assertIn(REAIS['concurso'],[i for x in topo for i in x['ids_membros']])
        self.assertNotIn(REAIS['curso'],[i for x in topo for i in x['ids_membros']])
        coletivo=next(a for a in self.saida if a['id']==REAIS['coletivo'])
        self.assertIn('639 beneficiários',coletivo['resumo'])
        self.assertIn('aposentadoria',coletivo['resumo'])
        self.assertNotIn('adicional',coletivo['resumo'])
        por_id={c['id']:c for c in self.cs}
        for itens in self.boletim['secoes'].values():
            for item in itens:
                fontes=[f for ident in item['ids_membros'] for f in por_id[ident]['fontes']]
                self.assertEqual(set(r.destinos(fontes,r.carregar_config())),set(r.destinos(item['fontes'],r.carregar_config())))

    def test_forense_rotina_e_unicamp(self):
        self.assertFalse(self.boletim['secoes']['sensiveis'])
        saida={a['id']:a for a in self.saida}
        self.assertTrue(saida[REAIS['forense']]['incluir'])
        self.assertEqual('policia_tecnico_cientifica_bombeiros',saida[REAIS['forense']]['editoria'])
        for caso in ('gestor109','gestor172','cofres','unicamp'):
            self.assertFalse(saida[REAIS[caso]]['incluir'])

    def test_oito_instrumentos_sete_municipios_com_identidades(self):
        item=next(x for itens in self.boletim['secoes'].values() for x in itens if REAIS['convenios'] in x['ids_membros'])
        self.assertEqual((8,7),(item['quantidade_instrumentos'],item['quantidade_municipios']))
        repetidos=[i for i in item['instrumentos'] if i['municipio']=='São Sebastião']
        self.assertEqual(2,len(repetidos));self.assertNotEqual(repetidos[0]['identificador'],repetidos[1]['identificador'])


if __name__=='__main__': unittest.main()
