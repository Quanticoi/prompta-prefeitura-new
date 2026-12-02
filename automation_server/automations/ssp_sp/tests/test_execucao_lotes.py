import json
import threading
import unittest

from test_relatorio import candidato, analise_modelo
import relatorio_ssp as r
from execucao_lotes import executar_lotes
from selecao_editorial import revisar_selecao


class ExecucaoLotesTests(unittest.TestCase):
    def test_reparo_reenvia_so_o_item_invalido_e_preserva_o_valido(self):
        cs = [candidato('valido'), candidato('corrigir')]
        chamadas = []
        def gerar(prompt, **kwargs):
            dados, _ = json.JSONDecoder().raw_decode(prompt.split('DADOS\n')[1])
            chamadas.append([c['id'] for c in dados])
            itens = [analise_modelo(c) for c in dados]
            if len(chamadas) == 1:
                itens[1]['resumo'] = 'Polícia Civil nomeia 999 policiais.'
            return r.serializar(itens)
        saida = r.analisar_candidatos(cs, 'DADOS\n{publicacoes}', gerar, r.carregar_config())
        self.assertEqual([['valido', 'corrigir'], ['corrigir']], chamadas)
        self.assertEqual(['valido', 'corrigir'], [a['id'] for a in saida])
        self.assertEqual(cs[0]['texto_integral'], saida[0]['resumo'])

    def test_cobertura_incompleta_nao_aceita_parcial_antes_do_reparo(self):
        cs = [candidato('a'), candidato('b')]
        chamadas = []
        def gerar(prompt, **kwargs):
            dados, _ = json.JSONDecoder().raw_decode(prompt.split('DADOS\n')[1])
            chamadas.append([c['id'] for c in dados])
            return r.serializar([analise_modelo(dados[0])])
        with self.assertRaisesRegex(r.ErroRelatorio, 'Cobertura inválida'):
            r.analisar_candidatos(cs, 'DADOS\n{publicacoes}', gerar, r.carregar_config())
        self.assertEqual([['a', 'b']] * 3, chamadas)

    def test_lotes_sobrepostos_preservam_ordem_e_limite(self):
        barreira = threading.Barrier(3)
        liberado = threading.Event()
        lock = threading.Lock()
        ativos = pico = 0

        def processar(lote):
            nonlocal ativos, pico
            with lock:
                ativos += 1
                pico = max(pico, ativos)
            barreira.wait(timeout=5)
            if lote[0] == 0:
                self.assertTrue(liberado.wait(timeout=5))
            else:
                liberado.set()
            with lock:
                ativos -= 1
            return lote[0]

        self.assertEqual(list(range(6)), executar_lotes([[n] for n in range(6)], processar,
                         {'chamadas_simultaneas': 3}, 'Teste'))
        self.assertEqual(3, pico)

    def test_falha_nao_submete_resto_nem_retorna_parcial(self):
        chamados = []
        def falhar(lote):
            chamados.append(lote)
            raise RuntimeError('modelo indisponível')
        with self.assertRaisesRegex(RuntimeError, 'indisponível'):
            executar_lotes([[n] for n in range(30)], falhar, {'chamadas_simultaneas': 4}, 'Teste')
        self.assertLessEqual(len(chamados), 4)

    def test_config_invalida_nao_chama_modelo(self):
        for valor in (True, 0, -1, 9, 1.5):
            with self.assertRaises(ValueError):
                executar_lotes([[1]], self.fail, {'chamadas_simultaneas': valor}, 'Teste')

    def test_ids_de_analise_e_revisao_nao_se_misturam(self):
        config = r.carregar_config() | {'max_candidatos_lote': 1, 'chamadas_simultaneas': 4}
        cs = [candidato(str(n)) for n in range(16)]
        def gerar(prompt, **kwargs):
            dados, _ = json.JSONDecoder().raw_decode(prompt.split('DADOS\n')[1])
            return r.serializar([analise_modelo(c) for c in dados])
        saida = r.analisar_candidatos(cs, 'DADOS\n{publicacoes}', gerar, config)
        self.assertEqual([c['id'] for c in cs], [a['id'] for a in saida])

        def revisar(prompt, **kwargs):
            from fixtures_complementar import resposta_revisao
            dados, _ = json.JSONDecoder().raw_decode(prompt.split('REVISÃO — DADOS\n')[1])
            por_id={c['id']:c for c in cs}
            return r.serializar([resposta_revisao(por_id[c['id']]) for c in dados])
        revisadas = revisar_selecao(cs, saida, revisar, config)
        self.assertEqual([c['id'] for c in cs], [a['id'] for a in revisadas])


if __name__ == '__main__':
    unittest.main()
