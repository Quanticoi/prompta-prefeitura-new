"""Cobertura, reparo restrito e contratos do caminho editorial único."""
import json
import unittest
from unittest.mock import Mock, patch

from test_relatorio import candidato
from fixtures_complementar import avaliacao
import relatorio_ssp as r
import analise_unica as u


def resposta(noticias=None, refs=None, processuais=None):
    return r.serializar(dict(noticias=noticias or [], processuais=processuais or [],
        excluidos=[dict(motivo='Rotina administrativa sem efeito operacional.', refs=refs)] if refs else []))


def noticia(c, ref=1):
    av = avaliacao(c)
    av.pop('motivo_inclusao')
    for campo in u.EVIDENCIAS:
        if av[campo]:
            n = 0 if campo == 'evidencia_vinculo' else 1
            av[campo] = dict(inicio=n, fim=n)
    return dict(ref=ref, editoria='policia_civil', resumo=c['texto_integral'],
                motivo='Ampliação expressa do atendimento.', fonte_inicio=1, fonte_fim=1,
                corporacao='PC', avaliacao=av)


class AnaliseUnicaTests(unittest.TestCase):
    def setUp(self):
        self.config = r.carregar_config()

    def test_edicao_inteira_uma_chamada_sem_cortes(self):
        cs = [candidato(f'{i:03}', 'Polícia Civil compra papel. ' * 80 + f'FIM{i}') for i in range(20)]
        gerar = Mock(return_value=resposta(refs=list(range(1, 21))))
        saidas = u.analisar(cs, gerar, lambda _: 180000, self.config)
        self.assertEqual(20, len(saidas))
        gerar.assert_called_once()
        for c in cs:
            self.assertIn(c['texto_integral'][-20:], gerar.call_args.args[0])
        self.assertEqual({c['id'] for c in cs}, {a['id'] for a in saidas})
        self.assertTrue(all(a['motivo_editorial'] and not a['incluir'] for a in saidas))

    def test_noticia_com_avaliacao_na_mesma_resposta(self):
        c = candidato()
        gerar = Mock(return_value=resposta([noticia(c)]))
        saida = u.analisar([c], gerar, lambda _: 100, self.config)
        self.assertTrue(saida[0]['incluir'])
        self.assertEqual('expansao_servico', saida[0]['avaliacao']['fundamento'])
        gerar.assert_called_once()

    def test_repara_so_ausente_preserva_decisao_aprovada(self):
        cs = [candidato('a'), candidato('b')]
        gerar = Mock(side_effect=[resposta(refs=[1]), resposta(refs=[2])])
        self.assertEqual(2, len(u.analisar(cs, gerar, lambda _: 100, self.config)))
        regs = json.JSONDecoder().raw_decode(gerar.call_args.args[0].split('PUBLICAÇÕES SELECIONADAS\n')[1])[0]
        self.assertEqual([2], [c['ref'] for c in regs])

    def test_duplicada_ou_ausente_nunca_vira_exclusao_implicita(self):
        for refs in ([], [1, 1], [999]):
            gerar = Mock(return_value=resposta(refs=refs))
            with self.assertRaises(r.ErroRelatorio):
                u.analisar([candidato()], gerar, lambda _: 100, self.config)
            self.assertEqual(2, gerar.call_count)

    def test_orcamento_divide_publicacoes_inteiras(self):
        cs = [candidato('a'), candidato('b')]
        def regs(p):
            return json.JSONDecoder().raw_decode(p.split('PUBLICAÇÕES SELECIONADAS\n')[1])[0]
        gerar = Mock(side_effect=lambda p, **_: resposta(refs=[x['ref'] for x in regs(p)]))
        saidas = u.analisar(cs, gerar, lambda p: len(regs(p))*100, self.config, limite_tokens=150)
        self.assertEqual(2, len(saidas))
        self.assertEqual(2, gerar.call_count)

    def test_limite_de_publicacoes_preserva_cobertura_completa(self):
        cs = [candidato(str(i)) for i in range(66)]
        def gerar(p, **kwargs):
            regs = json.JSONDecoder().raw_decode(p.split('PUBLICAÇÕES SELECIONADAS\n')[1])[0]
            self.assertLessEqual(len(regs), u.MAX_PUBLICACOES_CONTEXTO)
            return resposta(refs=[c['ref'] for c in regs])
        saidas = u.analisar(cs, gerar, lambda _: 100, self.config)
        self.assertEqual({c['id'] for c in cs}, {a['id'] for a in saidas})

    def test_grupo_vazio_nao_anula_decisoes_validas(self):
        obj = json.loads(resposta(refs=[1]))
        obj['excluidos'].append(dict(motivo='Sem outras exclusões.', refs=[]))
        gerar = Mock(return_value=r.serializar(obj))
        self.assertEqual(1, len(u.analisar([candidato()], gerar, lambda _: 100, self.config)))
        gerar.assert_called_once()

    def test_ordem_entrada_nao_muda_referencias(self):
        cs = [candidato('b'), candidato('a')]
        self.assertEqual(u.preparar(cs), u.preparar(list(reversed(cs))))

    def test_contrato_restringe_ids_e_estagios_do_reparo(self):
        c = candidato(texto='Policial foi condenado por sentença transitada em julgado.')
        s = u.esquema_reparo(c, self.config, 195)
        noticia = s['properties']['noticias']['items']['properties']
        self.assertEqual(['195'], noticia['ref']['enum'])
        self.assertIn('decidido', noticia['avaliacao']['properties']['estagio']['enum'])
        self.assertNotIn('homologado', noticia['avaliacao']['properties']['estagio']['enum'])
        s = u.esquema_reparo(candidato(texto='Servidor retorna de licença médica.'), self.config, 2)
        self.assertEqual(0, s['properties']['processuais']['maxItems'])

    def test_id_textual_do_contrato_preserva_mapeamento_local(self):
        payload = r.serializar(dict(noticias=[], processuais=[],
            excluidos=[dict(motivo='Rotina administrativa.', refs=['1'])]))
        saidas = u.analisar([candidato('hash-original')], Mock(return_value=payload), lambda _: 100, self.config)
        self.assertEqual('hash-original', saidas[0]['id'])

    def test_ato_maior_que_contexto_e_consolidado_antes_da_decisao(self):
        c = candidato(texto='Polícia Civil amplia DDM em Campinas. ' + 'Rotina. ' * 600)
        gerador = Mock(return_value=resposta(refs=[1]))
        def contar(p):
            return 200 if p.count('Rotina.') > 100 else 50
        with patch.object(r, 'consolidar_ato_grande', return_value={
                'trechos_literais': ['Polícia Civil amplia DDM em Campinas.'],
                'total_partes_analisadas': 3}) as consolidar:
            saidas = u.analisar([c], gerador, contar, self.config, limite_tokens=100)
        self.assertEqual(c, consolidar.call_args.args[0])
        self.assertEqual(1, len(saidas))
        self.assertEqual(c['texto_integral'], saidas[0]['evidencia'])
        self.assertIn('total_partes_analisadas', gerador.call_args.args[0])

    def test_numero_inventado_nunca_e_publicado(self):
        c = candidato()
        item = noticia(c)
        item['resumo'] += ' Com 987 vagas.'
        gerar = Mock(return_value=resposta([item]))
        with self.assertRaisesRegex(r.ErroRelatorio, '987'):
            u.analisar([c], gerar, lambda _: 100, self.config)
        self.assertEqual(2, gerar.call_count)

    def test_regras_editoriais_e_ranking_no_novo_caminho(self):
        from fixtures_complementar import corpus
        candidatos, analises = corpus()
        por_id = {a['id']: a for a in analises}
        itens = []
        for ref, c in enumerate(sorted(candidatos, key=lambda c: c['id']), 1):
            a = por_id[c['id']]
            item = noticia(c, ref)
            av = a['avaliacao'].copy()
            av.pop('motivo_inclusao')
            for campo in u.EVIDENCIAS:
                if av[campo]:
                    n = 0 if campo == 'evidencia_vinculo' else 1
                    av[campo] = dict(inicio=n, fim=n)
            item.update(resumo=a['resumo'], editoria=a['editoria'], corporacao=a['corporacao'], avaliacao=av)
            itens.append(item)
        saidas = u.analisar(candidatos, Mock(return_value=resposta(itens)), lambda _: 100, self.config)
        por_id = {a['id']: a for a in saidas}
        self.assertFalse(por_id['gestor-109']['incluir'])
        self.assertFalse(por_id['aviso-0']['incluir'])
        self.assertEqual('sensivel', por_id['interrupcao']['prioridade'])
        boletim = r.montar_boletim(candidatos, saidas, candidatos[0]['data_edicao'], self.config)
        plain, _ = r.renderizar(boletim, self.config)
        self.assertLess(plain.index('2.200'), plain.index('25 vagas'))

    def test_grupo_processual_exige_fato_e_preserva_numero(self):
        c = candidato(texto='Polícia Militar convoca no IPM 13BPMI-012/095/26.')
        payload = resposta(processuais=[dict(corporacao='PM', tipo='movimentacao_processual',
                              itens=[dict(ref=1, numero='13BPMI-012/095/26')])])
        saidas = u.analisar([c], Mock(return_value=payload), lambda _: 100, self.config)
        self.assertEqual('13BPMI-012/095/26', saidas[0]['numero_processo'])
        with self.assertRaises(r.ErroRelatorio):
            u.analisar([candidato()], Mock(return_value=payload), lambda _: 100, self.config)

    def test_R09_processo_disciplinar_de_outro_orgao_nao_vira_ssp(self):
        c = candidato(texto='SECRETARIA DA EDUCAÇÃO. Processo disciplinar SEDUC 292073/2023. Defesa intimada.')
        c.update(orgao='EDITAIS', setor='PROCURADORIA DE PROCEDIMENTOS DISCIPLINARES')
        payload = resposta(processuais=[dict(corporacao='SSP', tipo='movimentacao_processual',
                              itens=[dict(ref=1, numero=None)])])
        saidas = u.analisar([c], Mock(return_value=payload), lambda _: 100, self.config)
        self.assertFalse(saidas[0]['incluir'])
        self.assertEqual(c['id'], saidas[0]['id'])
        self.assertEqual(c['texto_integral'], saidas[0]['evidencia'])
        self.assertIn('R09', saidas[0]['motivo_editorial'])

    def test_duplicata_processual_so_converge_quando_exclusao_comprovada(self):
        grupo=dict(corporacao='PM', tipo='movimentacao_processual', itens=[dict(ref=1,numero=None)])
        payload=resposta(refs=[1],processuais=[grupo])
        externo=candidato(texto='Secretaria da Educação. Processo disciplinar SEDUC.')
        externo.update(orgao='Editais',setor='Educação')
        self.assertFalse(u.analisar([externo],Mock(return_value=payload),lambda _:100,self.config)[0]['incluir'])
        policial=candidato(texto='Polícia Militar convoca no IPM 13BPMI-012/095/26.')
        with self.assertRaisesRegex(r.ErroRelatorio,'duplicada'):
            u.analisar([policial],Mock(return_value=payload),lambda _:100,self.config)

    def test_reparo_limita_indices_sem_limitar_id_publicacao(self):
        s=u.esquema_reparo(candidato(),self.config,381,2)['properties']['noticias']['items']['properties']
        self.assertEqual(['381'],s['ref']['enum'])
        for chave in ('inicio','fim'):
            indice=s['avaliacao']['properties']['evidencia_relevancia']['properties'][chave]
            self.assertEqual((0,2),(indice['minimum'],indice['maximum']))

    def test_reparo_de_dois_fatos_na_mesma_faixa_exige_oracoes_distintas(self):
        primeira = 'Polícia Civil amplia o atendimento em Campinas.'
        segunda = 'Polícia Civil instala nova unidade em Santos.'
        c = candidato(texto=primeira + ' ' + segunda)
        n = noticia(c) | {'resumo': primeira}
        extra = {k: v for k, v in n.items() if k != 'ref'} | {'resumo': segunda}
        inicial = resposta([n | {'fatos_adicionais': [extra]}])
        def proposta(citacao):
            return resposta([n | {'citacao_fato': primeira,
                'fatos_adicionais': [extra | {'citacao_fato': citacao}]}])
        reparada = n | {'fatos_adicionais': [extra | {'fonte_inicio': 2, 'fonte_fim': 2}]}
        gerar = Mock(side_effect=[inicial, resposta([reparada])])
        item, = u.analisar([c], gerar, lambda _: 100, self.config)
        self.assertEqual(primeira, item['evidencia'])
        self.assertEqual(segunda, item['fatos_adicionais'][0]['evidencia'].strip())
        esquema = gerar.call_args.kwargs['esquema']['properties']['noticias']['items']
        self.assertNotIn('citacao_fato', esquema['properties'])
        for invalida in (primeira, 'frase inexistente'):
            with self.subTest(invalida=invalida), self.assertRaises(r.ErroRelatorio):
                u.analisar([c], Mock(return_value=proposta(invalida)), lambda _: 100, self.config)

    def test_novo_erro_no_reparo_corrige_so_a_publicacao_pendente(self):
        c = candidato('b')
        n = noticia(c, 2)
        respostas = [resposta([n | {'resumo': n['resumo'] + ' Ato 413/26.'}], refs=[1]),
                     resposta([n | {'corporacao': 'PM'}]), resposta([n])]
        gerar = Mock(side_effect=respostas)
        decisoes = u.analisar([candidato('a'), c], gerar, lambda _: 100, self.config)
        self.assertEqual([False, True], [d['incluir'] for d in decisoes])
        for chamada in gerar.call_args_list[1:]:
            dados = json.JSONDecoder().raw_decode(chamada.args[0].split('PUBLICAÇÕES SELECIONADAS\n')[1])[0]
            self.assertEqual([2], [d['ref'] for d in dados])
            props = chamada.kwargs['esquema']['properties']['noticias']['items']['properties']
            self.assertEqual(['PC'], props['corporacao']['enum'])
            self.assertEqual(['PC'], props['fatos_adicionais']['items']['properties']['corporacao']['enum'])
        self.assertIn('identificador completo', gerar.call_args_list[1].args[0])

    def test_reparo_vinculo_localiza_mencao_do_proprio_ato(self):
        c = candidato(texto='Descrição administrativa. ' * 35 + 'Destinado à Polícia Civil.')
        c.update(orgao='Educação', setor='Compras')
        registro, = u.preparar([c])[0]
        ultima = registro['trechos_fonte'][-1]['ref']
        for erro in ('Vínculo institucional não comprovado', 'Relação externa com SSP não comprovada'):
            self.assertIn(f'[{ultima}]', u.orientar_reparo(erro, registro))

    def test_revisao_por_fato_preserva_dois_fatos_do_mesmo_ato(self):
        partes = ['Polícia Civil amplia o atendimento em Campinas.', ' Polícia Civil instala unidade em Santos.']
        c = candidato(texto=''.join(partes))
        regs, _, mapas = u.preparar([c])
        triagem = dict(ref='1', destino='avaliar_fatos', motivo='Fatos selecionados para conferência individual.',
                       fatos=[dict(inicio=i, fim=i, acao=t.strip()) for i,t in enumerate(partes, 1)])
        gerar = Mock(side_effect=[r.serializar(triagem), *[
            resposta([noticia(c | {'texto_integral': parte})]) for parte in partes]])
        a = u.revisar_por_fato(regs[0], c, mapas[1], self.config, gerar, lambda _: 10, 100, 'briefing')
        self.assertEqual(partes, [f['evidencia'] for f in [a, *a['fatos_adicionais']]])
        boletim = r.montar_boletim([c], [a], c['data_edicao'], self.config)
        self.assertEqual([c['id'], c['id']], [f['id_ato'] for f in boletim['rastreio']])

    def test_revisao_por_fato_exige_decisao_explicita_e_faixas_validas(self):
        c = candidato()
        regs, _, mapas = u.preparar([c])
        base = dict(ref='1', destino='excluir', motivo='As menções a órgãos policiais são incidentais ao objeto da publicação.', fatos=[])
        def revisar(obj):
            return u.revisar_por_fato(regs[0], c, mapas[1], self.config,
                Mock(return_value=r.serializar(obj)), lambda _: 10, 100, 'briefing')
        self.assertFalse(revisar(base)['incluir'])
        for erro in [dict(ref='2'), dict(motivo=''), dict(destino='avaliar_fatos'),
                     dict(destino='avaliar_fatos', fatos=[dict(inicio=1, fim=9, acao='abre')])]:
            with self.subTest(erro=erro), self.assertRaises(r.ErroRelatorio):
                revisar(base | erro)

    def test_truncamento_em_pagina_posterior_preserva_fatos_e_fonte(self):
        def pagina(destino, i, j):
            return r.serializar(dict(ref='17', destino=destino, motivo='Fatos selecionados para conferência individual.',
                                    fatos=[dict(inicio=i, fim=j)]))
        gerar = Mock(side_effect=[pagina('continuar', 2, 3), u.SaidaTruncada('MAX_TOKENS'),
                                  pagina('avaliar_fatos', 6, 7)])
        faixas, _ = u.selecionar_faixas('fonte integral', 17, 20, gerar, lambda _: 10, 100)
        self.assertEqual([(2, 3), (6, 7)], faixas)
        esquemas = [c.kwargs['esquema']['properties']['fatos'] for c in gerar.call_args_list]
        self.assertEqual([8, 8, 1], [e['maxItems'] for e in esquemas])
        self.assertEqual([1, 4, 4], [e['items']['properties']['inicio']['minimum'] for e in esquemas])
        self.assertTrue(all(c.args[0].startswith('fonte integral') for c in gerar.call_args_list))

    def test_truncamento_persistente_ou_bloqueio_nao_exclui_publicacao(self):
        for erros in ([u.SaidaTruncada(), u.SaidaTruncada()], [ValueError('SAFETY')]):
            gerar = Mock(side_effect=erros)
            with self.subTest(erros=erros), self.assertRaises(type(erros[-1])):
                u.selecionar_faixas('fonte integral', 1, 20, gerar, lambda _: 10, 100)
            self.assertEqual(len(erros), gerar.call_count)

    def test_governador_mencionado_por_orgao_externo_nao_comprova_destinacao_ssp(self):
        for vinculo in ('institucional', 'externo_relevante'):
            c = candidato(texto='A Agência de Águas regulamenta as outorgas. O Governador homologa a emergência.')
            c.update(orgao='Meio Ambiente', setor='Agência de Águas')
            item = noticia(c) | {'corporacao': None}
            item['avaliacao']['vinculo'] = vinculo
            saida, = u.analisar([c], Mock(return_value=resposta([item])), lambda _: 100, self.config)
            self.assertFalse(saida['incluir'])
            self.assertIn('R09', saida['motivo_editorial'])

    def test_afastamento_coletivo_so_publica_contagem_expressa_na_fonte(self):
        for quant in ('', '12 '):
            c = candidato(texto=f'A Polícia Militar autoriza o afastamento de {quant}policiais militares abaixo relacionados para operação de resgate.')
            c.update(orgao='Polícia Militar')
            s = 'A Polícia Militar autoriza o afastamento de 12 policiais militares para operação de resgate.'
            item = noticia(c) | {'resumo': s, 'corporacao': 'PM'}
            saida, = u.analisar([c], Mock(return_value=resposta([item])), lambda _: 100, self.config)
            self.assertEqual(s.replace('12 ', quant), saida['resumo'])

    def test_edital_externo_com_multiplos_processos_recebe_uma_exclusao_comprovada(self):
        c = candidato(texto='Educação. Processo disciplinar EDU 100. Processo disciplinar EDU 200.')
        c.update(orgao='Editais', setor='Procuradoria de procedimentos disciplinares')
        grupo = dict(corporacao='SSP', tipo='movimentacao_processual',
                     itens=[dict(ref=1, numero='EDU 100'), dict(ref=1, numero='EDU 200')])
        gerar = Mock(return_value=resposta(processuais=[grupo]))
        item, = u.analisar([c], gerar, lambda _: 100, self.config)
        self.assertFalse(item['incluir'])
        self.assertIn('R09', item['motivo_editorial'])
        gerar.assert_called_once()
        policial = candidato(texto='Polícia Militar convoca no IPM 100 e no IPM 200.')
        grupo.update(corporacao='PM', itens=[dict(ref=1, numero='100'), dict(ref=1, numero='200')])
        with self.assertRaisesRegex(r.ErroRelatorio, 'duplicada'):
            u.analisar([policial], Mock(return_value=resposta(processuais=[grupo])), lambda _: 100, self.config)
