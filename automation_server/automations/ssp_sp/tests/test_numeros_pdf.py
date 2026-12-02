"""Regressão da falha da interface em 18/11; trechos do CSV local preservado."""
import unittest
from test_relatorio import candidato, analise
import relatorio_ssp as r


NUMEROS = ('1025829-47.2024.8.26.0576', '1007837-38.2025.8.26.0576',
           '1001736-93.2024.8.26.0390')


class NumerosPDFTests(unittest.TestCase):
    def test_hifen_entre_turma_e_processo_nao_e_parte_do_numero(self):
        c=candidato(texto='Polícia Civil divulga TURMA 15/2026- Processo 051/SCC/2026.')
        a=analise(c,resumo='Polícia Civil divulga turma 15/2026.')
        r.validar_resposta(r.serializar([a]),[c],r.carregar_config())
        with self.assertRaises(r.ErroRelatorio):
            r.validar_resposta(r.serializar([a|{'resumo':'Polícia Civil divulga turma 16/2026.'}]),[c],r.carregar_config())
    def test_intervalo_real_sem_ano_preserva_precisao_da_fonte(self):
        fonte = ('Polícia Civil divulga concluintes do curso realizado no período de '
                 '09/11 à 13/11, das 19h às 22h, e a prova no dia 14/11/2026.')
        for periodo in ('de 09 a 13 de novembro de 2026',
                        'entre 09 e 13 de novembro de 2026',
                        'de 9 até 13 de novembro'):
            original = 'Polícia Civil conclui curso ' + periodo + ', com prova em 14 de novembro.'
            saida = r.preservar_intervalos_sem_ano(original, fonte)
            self.assertIn('de 09/11 a 13/11', saida)
            self.assertNotIn('2026', saida)
            c = candidato(texto=fonte)
            r.validar_resposta(r.serializar([analise(c, resumo=saida)]), [c], r.carregar_config())

    def test_intervalo_nao_corrige_dia_mes_ou_id_diferente(self):
        fonte = 'Polícia Civil conclui curso no período de 09/11 à 13/11, com prova em 14/11/2026.'
        for periodo in ('de 08 a 13 de novembro de 2026', 'de 09 a 12 de novembro de 2026',
                        'de 09 a 13 de dezembro de 2026'):
            resumo = 'Curso ' + periodo + '.'
            self.assertEqual(resumo, r.preservar_intervalos_sem_ano(resumo, fonte))
            c = candidato(texto=fonte)
            with self.assertRaises(r.ErroRelatorio):
                r.validar_resposta(r.serializar([analise(c, resumo=resumo)]), [c], r.carregar_config())
        resumo = 'Curso de 09 a 13 de novembro de 2026.'
        for falsa_fonte in ('Processo DE09/11 a 13/11', 'período de 09/11 a 13/11/2025',
                            'período de 09/11 a 13/11-ABC', 'período de 39/11 a 13/11'):
            self.assertEqual(resumo, r.preservar_intervalos_sem_ano(resumo, falsa_fonte))

    def test_datas_enumeradas_exigem_cada_dia_mes_e_ano(self):
        c = candidato(texto='Polícia Civil abre curso nos dias 07/12/2026 e 08/12/2026.')
        a = analise(c, resumo='Polícia Civil abre curso nos dias 07 e 08 de dezembro de 2026.')
        r.validar_resposta(r.serializar([a]), [c], r.carregar_config())
        for falso in ('06 e 08 de dezembro de 2026', '07 e 08 de novembro de 2026'):
            with self.assertRaises(r.ErroRelatorio):
                r.validar_resposta(r.serializar([analise(c, resumo='Curso nos dias '+falso+'.')]), [c], r.carregar_config())
        c = candidato(texto='Curso nos dias 10/12, 14/12 e 16/12/2026 das 9h às 16h30.')
        a = analise(c, resumo='Curso nos dias 10, 14 e 16 de dezembro de 2026.')
        r.validar_resposta(r.serializar([a]), [c], r.carregar_config())

    def test_data_mista_mes_escrito_preserva_dia_mes_e_ano(self):
        c=candidato(texto='Polícia Civil agenda audiência para 01/DEZEMBRO/2026, às 15:00 HORAS.')
        for data in ['01/12/2026','1 de dezembro de 2026']:
            a=analise(c,resumo='Polícia Civil agenda audiência para '+data+', às 15h.')
            r.validar_resposta(r.serializar([a]),[c],r.carregar_config())
        for data in ['02/12/2026','01/11/2026','01/12/2025']:
            with self.assertRaises(r.ErroRelatorio):
                r.validar_resposta(r.serializar([analise(c,resumo='Audiência em '+data+'.')]),[c],r.carregar_config())

    def test_horarios_equivalentes_sem_alterar_hora_ou_minuto(self):
        for origem, destinos in [('15:00 HORAS', ['15h', '15h00', '15 horas']),
                                  ('09h30', ['9:30', '09h30', '9:30 horas']),
                                  ('8 horas', ['08h', '8:00'])]:
            c = candidato(texto='Polícia Civil agenda audiência às ' + origem + '.')
            for destino in destinos:
                with self.subTest(origem=origem, destino=destino):
                    a = analise(c, resumo='Polícia Civil agenda audiência às ' + destino + '.')
                    r.validar_resposta(r.serializar([a]), [c], r.carregar_config())
                    self.assertIn(origem, c['texto_integral'])

    def test_horario_divergente_nao_e_comprovado_por_quantidades(self):
        c = candidato(texto='Polícia Civil agenda audiência às 15:00 HORAS, com 30 testemunhas e 16 advogados.')
        for horario in ['15h30', '16h', '15:30', '16:00']:
            with self.subTest(horario=horario):
                a = analise(c, resumo='Polícia Civil agenda audiência às ' + horario + '.')
                with self.assertRaises(r.ErroRelatorio):
                    r.validar_resposta(r.serializar([a]), [c], r.carregar_config())
        self.assertEqual([], r.horarios_escritos('Processo 999-15h/2026, 25:00, 15:99, 24h, 15hA.'))

    def validar(self, numero, fonte, marcador=''):
        c=candidato(texto=fonte)
        a=analise(c,resumo='Ato referente ao Processo '+marcador+numero+'.',
                  numero_processo=numero,corporacao=None,editoria='outros_orgaos_poderes')
        return r.validar_resposta(r.serializar([a]),[c],r.carregar_config())[0]

    def test_tres_processos_reais_com_marcador_e_virgula_colados(self):
        for numero in NUMEROS:
            fonte='proferida nos autos do Processo nº'+numero+',em trâmite peranteo Anexo do Juizado'
            with self.subTest(numero=numero):
                self.assertEqual({numero},r.numeros(fonte))
                for marcador in ('','nº','nº '):
                    a=self.validar(numero,fonte,marcador)
                    self.assertEqual(fonte,a['evidencia'])
                    self.assertEqual(numero,a['numero_processo'])

    def test_variacoes_tipograficas_sem_mudar_digitos(self):
        for marcador in ('nº','n°','n.','n.º','n.o','Nº'):
            fonte='Processo '+marcador+NUMEROS[0]+',conforme decisão.'
            with self.subTest(marcador=marcador):
                self.validar(NUMEROS[0],fonte)

    def test_numero_alterado_e_fragmento_continuam_bloqueados(self):
        for numero in NUMEROS:
            fonte='Processo nº'+numero+',em trâmite.'
            for falso in ('9'+numero[1:],numero.replace('.2024.','.2023.').replace('.2025.','.2023.'),
                          numero[:-1]+'9',numero.split('-',1)[1]):
                with self.subTest(numero=numero,falso=falso):
                    self.assertFalse(r.processo_presente(falso,fonte))
                    with self.assertRaises(r.ErroRelatorio): self.validar(falso,fonte)

    def test_sufixo_sem_separador_nao_e_removido(self):
        for sufixo in ('A','0','em','-1','/2','.1'):
            fonte='Processo nº'+NUMEROS[0]+sufixo+'.'
            with self.subTest(sufixo=sufixo):
                self.assertFalse(r.processo_presente(NUMEROS[0],fonte))
                with self.assertRaises(r.ErroRelatorio): self.validar(NUMEROS[0],fonte)

    def test_valores_decimais_e_ids_alfanumericos_preservados(self):
        self.assertEqual({'134,10','13BPMI-012/095/26'},r.numeros('R$ 134,10; IPM 13BPMI-012/095/26'))

    def test_datas_coladas_a_patentes_dos_dois_atos_reais(self):
        for data,patente in [('21-10-26','2º Ten PM'),('20-10-26','3º Sgt PM')]:
            fonte='Polícia Militar reforma ex officio, a contar de '+data+','+patente+'.'
            c=candidato(texto=fonte)
            resumo=fonte.replace(data+',',data+', ')
            a=analise(c,resumo=resumo,corporacao='PM',editoria='policia_militar')
            saida=r.validar_resposta(r.serializar([a]),[c],r.carregar_config())[0]
            self.assertEqual(fonte,saida['evidencia'])
            self.assertEqual({data,patente[0]},r.numeros(fonte))
            for errado in (resumo.replace(data,'22-10-26'),resumo.replace(patente,'4º Sgt PM')):
                with self.assertRaises(r.ErroRelatorio):
                    r.validar_resposta(r.serializar([a|{'resumo':errado}]),[c],r.carregar_config())

    def test_separacao_de_ordinal_nao_altera_decimal_ou_fragmento_de_id(self):
        for texto in ('R$ 134,10','Processo DP-21-10-26,2º','Processo 121-10-26,2º','Data 32-10-26,2º Ten'):
            self.assertEqual(texto,r.separar_marcadores_numericos(texto))

    def test_data_colada_a_preposicao_com_contexto_temporal(self):
        fonte='Polícia Civil conclui curso realizado no período de09/11 a 13/11/2026.'
        c=candidato(texto=fonte)
        a=analise(c,resumo=fonte.replace('de09/11','de 09/11'))
        saida=r.validar_resposta(r.serializar([a]),[c],r.carregar_config())[0]
        self.assertEqual(fonte,saida['evidencia'])
        self.assertIn('09/11',r.numeros(fonte))
        with self.assertRaises(r.ErroRelatorio):
            r.validar_resposta(r.serializar([a|{'resumo':a['resumo'].replace('09/11','08/11')}]),[c],r.carregar_config())

    def test_data_contextual_nao_libera_fragmento_de_identificador(self):
        for fonte in ('Processo DE09/11','Identificador de09/11','período de32/11','período de09/11/2026-A'):
            self.assertNotIn('09/11',r.numeros(fonte))
            self.assertFalse(r.processo_presente('09/11',fonte))

    def test_compostos_com_espacos_exigem_todos_os_digitos_e_limites(self):
        fonte='Polícia Civil registra Processo 11GB- 008/911/25 e valor R$ 19.3 00,0 0.'
        c=candidato(texto=fonte)
        a=analise(c,resumo='Polícia Civil registra Processo 11GB-008/911/25 e valor R$ 19.300,00.')
        self.assertEqual(fonte,r.validar_resposta(r.serializar([a]),[c],r.carregar_config())[0]['evidencia'])
        for resumo in ('Polícia Civil registra 008/911/25.',
                       'Polícia Civil registra 11GB-009/911/25.',
                       'Polícia Civil registra R$ 19.301,00.'):
            with self.assertRaises(r.ErroRelatorio):
                r.validar_resposta(r.serializar([a|{'resumo':resumo}]),[c],r.carregar_config())

    def test_espacos_nao_fundem_contagens_inteiras(self):
        c=candidato(texto='Polícia Civil registra os valores 2 5.')
        with self.assertRaises(r.ErroRelatorio):
            r.validar_resposta(r.serializar([analise(c,resumo='Polícia Civil registra 25.')]),[c],r.carregar_config())

    def test_data_colada_a_horario_preserva_limites_e_digitos(self):
        fonte='Polícia Militar abre sessão em 01/12/2026às 09h00min.'
        self.assertIn('01/12/2026',r.numeros(fonte))
        self.assertTrue(r.processo_presente('01/12/2026',fonte))
        self.assertFalse(r.processo_presente('02/12/2026',fonte))
        for invalido in ('ID-01/12/2026às 09h00min','01/12/2026ABC','32/12/2026às 09h00min'):
            self.assertEqual(invalido,r.separar_marcadores_numericos(invalido))


if __name__=='__main__': unittest.main()
