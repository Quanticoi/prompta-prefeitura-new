"""Atos SINTÉTICOS para regressão editorial; não são provas da edição real."""
from test_relatorio import candidato, analise


def avaliacao(c, **campos):
    return dict(tipo_ato='expansao', estagio='em_andamento',
                fundamento='expansao_servico', motivo_inclusao='Expansão expressa do serviço.',
                evidencia_relevancia=c['texto_integral'], vinculo='institucional',
                evidencia_vinculo=c['orgao'], alcance='municipal',
                evidencia_alcance=c['texto_integral'], efeito_servico='ampliacao',
                urgencia='sem_prazo', evidencia_urgencia=None,
                risco=None, motivo_sensibilidade=None, evidencia_sensibilidade=None,
                municipio=None, data_referencia=None, identificador_ato=None,
                instrumentos=[]) | campos


def caso(ident, texto, resumo=None, **campos):
    c = candidato(ident, texto)
    a = analise(c, resumo=resumo or texto)
    a['avaliacao'] = avaliacao(c, **campos)
    return c, a


def resposta_revisao(c, a=None, **campos):
    a = a or analise(c)
    return dict(id=c['id'], incluir=a['incluir'], resumo=a['resumo'], impacto=a['impacto'],
                motivo_editorial=a['motivo_editorial'],
                avaliacao=a.get('avaliacao', avaliacao(c))) | campos


def risco_documentado(c, a):
    """Adiciona fato adverso explícito a fixtures de teste de posição única."""
    fato='Polícia Civil registra interrupção do atendimento por falha estrutural.'
    c['texto_integral']+=' '+fato
    a['evidencia']=c['texto_integral']
    a['avaliacao']=avaliacao(c,tipo_ato='processual' if a['tipo_agrupamento'] else 'outro',
        fundamento='processual' if a['tipo_agrupamento'] else 'expansao_servico',
        risco='interrupcao_servico',motivo_sensibilidade='Atendimento interrompido.',evidencia_sensibilidade=fato)
    return a


def corpus():
    pares = [
        caso('pm-concurso', 'Polícia Militar homologa concurso estadual para 2.200 cargos de Aluno-Soldado.',
             tipo_ato='concurso', estagio='homologado', fundamento='efetivo_amplo',
             alcance='estadual', efeito_servico='oportunidade'),
        caso('pc-curso', 'Polícia Civil abre inscrições para curso de criptoativos com 25 vagas.',
             tipo_ato='curso', estagio='aberto', fundamento='capacitacao', alcance='unidade', efeito_servico='oportunidade'),
        caso('forense', 'Polícia Técnico-Científica autoriza aquisição de equipamento forense para perícias de crimes sexuais.',
             tipo_ato='aquisicao', fundamento='capacidade_operacional', alcance='unidade'),
        caso('delegados', 'Polícia Civil reconhece, por decisão judicial, o adicional durante licença de saúde para 639 delegados beneficiários.',
             tipo_ato='decisao_coletiva', estagio='decidido', fundamento='direito_coletivo', alcance='coletivo', efeito_servico='procedimento'),
        caso('interrupcao', 'Polícia Civil comunica interrupção do atendimento da delegacia de Campinas por falha estrutural.',
             resumo='Polícia Civil comunica interrupção do atendimento da delegacia de Campinas.',
             tipo_ato='outro', estagio='em_andamento', fundamento='expansao_servico', efeito_servico='continuidade',
             risco='interrupcao_servico', motivo_sensibilidade='falha estrutural',
             evidencia_sensibilidade='interrupção do atendimento da delegacia de Campinas por falha estrutural'),
    ]
    for n in (109, 172):
        pares.append(caso('gestor-'+str(n), f'Polícia Civil designa gestor do contrato DA {n}/2026 para equipamento tático.',
                          tipo_ato='designacao_gestor', fundamento='sem_excecao', efeito_servico='nenhum'))
    for n in range(4):
        pares.append(caso('aviso-'+str(n), f'Bombeiros notificam estabelecimento {n+1} em Presidente Prudente com advertência após vistoria em 17/11/2026.',
                          tipo_ato='advertencia', estagio='notificado', fundamento='sem_excecao', efeito_servico='nenhum',
                          municipio='Presidente Prudente', data_referencia='17/11/2026'))
    for c, a in pares:
        if c['id'].startswith('pm-'):
            c.update(orgao='Polícia Militar'); a.update(editoria='policia_militar', corporacao='PM')
        elif c['id']=='forense':
            c.update(orgao='Polícia Técnico-Científica'); a.update(editoria='policia_tecnico_cientifica_bombeiros', corporacao='PTC')
        elif c['id'].startswith('aviso-'):
            c.update(orgao='Corpo de Bombeiros'); a.update(editoria='policia_tecnico_cientifica_bombeiros', corporacao='CB')
        a['avaliacao']['evidencia_vinculo']=c['orgao']
    return [c for c,a in pares], [a for c,a in pares]
