"""Política editorial local R01–R10 sobre análises estruturadas e fontes preservadas.

A IA propõe metadados. Evidências, exceções, posição, chaves e totais são
validados/calculados aqui; nada consulta a rede ou modifica a coleta/envio.
"""
import copy
import re
from collections import defaultdict
from datetime import datetime

from relatorio_ssp import (ErroRelatorio, casos_do_candidato, normalizar_texto,
                          normalizar_processo, processo_presente, sem_acentos, datas_escritas)

ENUMS = {
    'tipo_ato': ['concurso','decisao_coletiva','norma','expansao','aquisicao','manutencao',
                 'curso','designacao_gestor','suprimentos','advertencia','interdicao',
                 'cassacao','sancao_fornecedor','extincao_ajuste','convenio','processual','outro'],
    'estagio': ['homologado','autorizado','aberto','firmado','notificado','interditado',
                'cassado','decidido','proposto','em_andamento','outro'],
    'fundamento': ['efetivo_amplo','direito_coletivo','norma_ampla','expansao_servico',
                   'capacidade_operacional','capacitacao','fiscalizacao_relevante','processual',
                   'caso_monitorado','outro_fato_relevante','sem_excecao'],
    'vinculo': ['institucional','externo_relevante','ausente'],
    'alcance': ['estadual','coletivo','municipal','unidade','individual'],
    'efeito_servico': ['ampliacao','continuidade','procedimento','oportunidade','nenhum'],
    'urgencia': ['imediata','prazo_explicito','sem_prazo'],
    'risco': ['interrupcao_servico','irregularidade_apontada','efeito_judicial','caso_monitorado'],
}
TEXTOS = ['motivo_inclusao','evidencia_relevancia','evidencia_vinculo','evidencia_alcance']
OPCIONAIS = ['evidencia_urgencia','motivo_sensibilidade','evidencia_sensibilidade',
             'municipio','data_referencia','identificador_ato']
CAMPOS = set(ENUMS) | set(TEXTOS) | set(OPCIONAIS) | {'instrumentos'}
ROTINAS = {'designacao_gestor','suprimentos','advertencia','sancao_fornecedor','extincao_ajuste'}
NOTIFICACOES = {'advertencia','interdicao','cassacao'}
CLASSES = {'efetivo_amplo':'A','direito_coletivo':'A','norma_ampla':'A',
           'expansao_servico':'B','capacidade_operacional':'B','capacitacao':'C'}
INSTITUICOES = {
    'policia_civil': r'policia civil|delegacia (?:geral|seccional|de policia)|departamento estadual de investigacoes criminais',
    'policia_militar': r'policia militar|comando de policiamento|batalhao de policia|\bpmesp\b|centro de material belico|centro de suprimento e manutencao de armamento',
    'policia_tecnico_cientifica_bombeiros': r'policia tecnico.cientifica|policia cientifica|instituto de criminalistica|instituto medico.legal|bombeiros',
    'ssp_gabinete': r'secretaria da seguranca publica|\bssp\b',
    'governador_casa_civil': r'governador|casa civil|governo do estado',
}


def esquema_avaliacao():
    props = {k: {'type':'STRING','enum':v} for k,v in ENUMS.items()}
    props['risco']['nullable'] = True
    props.update({k:{'type':'STRING'} for k in TEXTOS})
    props.update({k:{'type':'STRING','nullable':True} for k in OPCIONAIS})
    iprops = {k:{'type':'STRING','nullable':k!='evidencia'}
              for k in ('identificador','municipio','objeto','evidencia')}
    props['instrumentos'] = {'type':'ARRAY','items':{'type':'OBJECT','properties':iprops,'required':list(iprops)}}
    return {'type':'OBJECT','properties':props,'required':list(props)}


def texto_fonte(c):
    return ' '.join(str(c.get(k) or '') for k in ('orgao','setor','decisao','texto_integral'))


def literal(valor, fonte, campo):
    if not valor or valor in fonte: return valor
    # Somente espaços de extração: recupera o trecho original, sem trocar
    # letras, pontuação, acentos ou dígitos, nem aceitar reticências/paráfrases.
    compacto=''.join(fonte.split()).casefold(); buscado=''.join(valor.split()).casefold()
    inicio=compacto.find(buscado) if buscado else -1
    if inicio>=0:
        offsets=[i for i,c in enumerate(fonte) if not c.isspace() for _ in c.casefold()]
        return fonte[offsets[inicio]:offsets[inicio+len(buscado)-1]+1]
    raise ErroRelatorio(f'{campo}: evidência/valor não literal na fonte')


def data_normalizada(valor):
    for formato in ('%d/%m/%Y','%d/%m/%y','%Y-%m-%d','%d-%m-%Y'):
        try: return datetime.strptime(valor,formato).date().isoformat()
        except ValueError: pass
    datas=datas_escritas(valor)
    if len(datas)==1 and datas[0][2]:
        dia,mes,ano,_=datas[0]
        return datetime(ano,mes,dia).date().isoformat()
    raise ErroRelatorio('Data de referência sem data completa verificável')


def generico(texto):
    return bool(texto and re.search(
        r'melhora.{0,35}(?:eficiencia|qualidade das provas)|acelerar investigacoes|'
        r'refor[cç]a.{0,70}(?:seguranca|transparencia|capacidade)|fortalece.{0,40}(?:imagem|seguranca)|'
        r'garant.{0,60}(?:seguranca|transparencia|correta aplicacao)|integridade dos contratos|'
        r'fortalecendo a eficiencia|condutas investigadas comprometem', sem_acentos(texto)))


def risco_comprovado(v, c, config):
    evidencia = sem_acentos(v['evidencia_sensibilidade'] or '')
    if not evidencia or not v['motivo_sensibilidade'] or generico(v['motivo_sensibilidade']):
        return False
    if v['vinculo']=='ausente':
        return False
    # Negação expressa impede transformar ausência de risco em problema.
    if re.search(r'sem (?:risco|irregularidade|interrupcao)|nao (?:houve|ha|ocorreu)', evidencia):
        return False
    if v['risco']=='caso_monitorado':
        return bool(casos_do_candidato(c, config))
    padroes = {
        'interrupcao_servico': (r'interromp|interrup|suspend|suspens|paralis', r'atendimento|servico|operacao|delegacia'),
        'irregularidade_apontada': (r'irregularidade|fraude|ilegalidade', r'apont|constat|identific|apur|conclu'),
        'efeito_judicial': (r'judicial|tribunal|juiz', r'suspens|interrup|proib|anul|restri|bloque'),
    }
    return v['risco'] in padroes and all(re.search(p,evidencia) for p in padroes[v['risco']])


def estagios_permitidos(c):
    estagios={'homologado':r'homolog','autorizado':r'autoriz|aprovo|aprova', 'aberto':r'abre|abert|convoca',
              'firmado':r'firma|assinatura|assinado|celebrado|data de celebracao','notificado':r'notific|advert|intima|edital|comunicado',
              'interditado':r'interdit','cassado':r'cassac|cassad',
              'decidido':r'decisao|decide|decid|sentenca|deferid|deferim|resolve|determina|aplicad|delibera|nao conhec|negou|nego provimento|condenad|transitad[ao] em julgado','proposto':r'propo|projeto'}
    fonte=sem_acentos(texto_fonte(c))
    return [e for e,p in estagios.items() if re.search(p,fonte)]+['em_andamento','outro']


def validar_avaliacao(v, c, incluir=True):
    if not isinstance(v,dict) or set(v)!=CAMPOS:
        raise ErroRelatorio('Contrato da avaliação editorial inválido')
    for campo, enums in ENUMS.items():
        if campo=='risco' and v[campo] is None:
            continue
        if not isinstance(v[campo],str) or v[campo] not in enums:
            raise ErroRelatorio('Enum editorial desconhecido: '+campo)
    for campo in TEXTOS:
        if not isinstance(v[campo],str) or not v[campo].strip():
            raise ErroRelatorio('Justificativa/evidência editorial obrigatória: '+campo)
    for campo in OPCIONAIS:
        if v[campo] is not None and (not isinstance(v[campo],str) or not v[campo].strip()):
            raise ErroRelatorio('Campo editorial opcional inválido: '+campo)
    fonte = texto_fonte(c)
    if not isinstance(v['instrumentos'],list):
        raise ErroRelatorio('Instrumentos devem ser registros, não total inferido')
    # Exclusão exige motivo e evidência, mas seus metadados não publicados
    # (estágio, prioridade, datas) não podem bloquear o relatório.
    if not incluir:
        for campo in ('evidencia_relevancia','evidencia_vinculo'):
            v[campo]=literal(v[campo],fonte,campo)
        return
    if v['tipo_ato'] not in NOTIFICACOES:
        v['data_referencia']=None
        v['municipio']=None
    if v['tipo_ato']!='convenio':
        # Estes registros só alimentam contagens de convênios. Contratos
        # comuns mantêm resumo/fontes, sem metadados de instrumento publicados.
        v['instrumentos']=[]
    for campo in ['evidencia_relevancia','evidencia_vinculo','evidencia_alcance',
                  'evidencia_sensibilidade','evidencia_urgencia','municipio','data_referencia']:
        v[campo]=literal(v[campo], fonte, campo)
    fonte_identificador=re.sub(r'(?<=\d)\.pdf(?=$|[\s,;])',' ',fonte,flags=re.I)
    if v['identificador_ato'] and not processo_presente(v['identificador_ato'],fonte_identificador):
        # Metadado opcional usado somente para deduplicar fatos. Sem prova,
        # não deduz identidade entre publicações; preserva cada ID/fonte.
        # Identificadores escritos no resumo continuam sujeitos a validar_fatos.
        v['identificador_ato']=None
    if v['data_referencia']: data_normalizada(v['data_referencia'])
    opcoes=estagios_permitidos(c)
    if v['estagio'] not in opcoes:
        raise ErroRelatorio('Estágio editorial não comprovado na fonte; reavalie: '+
                            ', '.join(opcoes)+'. Preserve o estágio literal no resumo')
    for tipo,padrao in [('advertencia',r'advert'),('interdicao',r'interdit'),('cassacao',r'cassac|cassad')]:
        if v['tipo_ato']==tipo and not re.search(padrao,sem_acentos(fonte)):
            raise ErroRelatorio('Tipo de fiscalização não comprovado')
    if v['urgencia']!='sem_prazo' and (not v['evidencia_urgencia'] or not re.search(
            r'imediat|emergenc|prazo|ate\b|dias|\d{1,2}/\d{1,2}/\d{4}',sem_acentos(v['evidencia_urgencia']))
            and not datas_escritas(v['evidencia_urgencia'])):
        # Sem prova, não antecipa o item no ranking. Nenhuma urgência é publicada.
        v['urgencia']='sem_prazo'
        v['evidencia_urgencia']=None
    if v['alcance']=='estadual' and not re.search(r'estadual|estado|todos os municipios',sem_acentos(v['evidencia_alcance'])):
        v['alcance']='coletivo' if re.search(r'beneficiarios|servidores|policiais|cargos|vagas',sem_acentos(v['evidencia_alcance'])) else 'unidade'
    if v['alcance']=='coletivo' and not re.search(r'coletiv|beneficiarios|servidores|delegados|policiais|cargos|vagas|frota|veiculos|unidades|orgaos',sem_acentos(v['evidencia_alcance'])):
        v['alcance']='unidade'
    if not isinstance(v['instrumentos'],list):
        raise ErroRelatorio('Instrumentos devem ser registros, não total inferido')
    for inst in v['instrumentos']:
        if not isinstance(inst,dict) or set(inst)!={'identificador','municipio','objeto','evidencia'}:
            raise ErroRelatorio('Instrumento inválido')
        if not isinstance(inst['evidencia'],str) or not inst['evidencia'].strip():
            raise ErroRelatorio('Instrumento sem evidência')
        inst['evidencia']=literal(inst['evidencia'],fonte,'instrumento')
        # Uma linha de tabela pode atravessar a divisão entre dois trechos.
        # Recupere a própria linha somente quando as três colunas coincidirem.
        colunas = [inst[k] for k in ('identificador', 'municipio', 'objeto')]
        if all(isinstance(v, str) and v.strip() for v in colunas):
            padrao = r'\s+'.join(r'\s*'.join(re.escape(c) for c in v if not c.isspace())
                                  for v in colunas)
            linha = re.search(r'(?<!\w)' + padrao + r'(?!\w)', fonte, re.I)
            if linha:
                inst['evidencia'] = linha[0]
        for campo in ('identificador','municipio','objeto'):
            valor=inst[campo]
            if valor is not None and (not isinstance(valor,str) or not valor.strip()):
                raise ErroRelatorio('Campo de instrumento inválido')
            try:
                inst[campo]=literal(valor,inst['evidencia'],'instrumento.'+campo)
            except ErroRelatorio:
                if campo != 'municipio':
                    raise
                # R08: município é opcional. Sem prova, não inventa nem conta
                # cidades; mantém o ato e os demais dados verificáveis.
                inst[campo]=None
        ident=inst['identificador']
        if ident and not processo_presente(ident,inst['evidencia']):
            raise ErroRelatorio('Identificador de instrumento incompleto ou sem formato seguro; use null')
        if ident and (not re.search(r'\d',ident) or not re.search(r'[/\-]',ident)):
            # Número isolado pode ser demanda/orçamento. Não o conta como convênio.
            inst['identificador']=None
    if v['instrumentos'] and v['tipo_ato']!='convenio':
        raise ErroRelatorio('Instrumentos fora de um ato de convênio')


def validar_vinculo(item, candidato, v):
    # O cabeçalho pode identificar o emissor externo, enquanto a destinação
    # à SSP está no trecho do ato. Ambos já foram recuperados da mesma fonte.
    vinculo=sem_acentos(v['evidencia_vinculo']+' '+v['evidencia_relevancia'])
    hierarquia=sem_acentos(' '.join(str(candidato.get(k) or '') for k in ('orgao','setor')))
    legislativo=any('atos legislativos' in sem_acentos(f.get('caderno',''))
                    for f in candidato['fontes'])
    relacao_legislativa=(legislativo and
        re.search(r'projeto de lei|\bpl\s+\d|requerimento|propositura',vinculo) and
        re.search(r'(?:propost|demand|proposi).{0,200}seguranca publica|'
                  r'seguranca publica.{0,200}(?:propost|demand|proposi)|'
                  r'instalacao de cameras de reconhecimento facial.{0,160}(?:metro|cptm|via publica)',vinculo))
    if relacao_legislativa:
        # Relação temática explícita no ato legislativo não implica filiação
        # à SSP. Mantém a origem e não presume que a proposta já foi executada.
        v['vinculo']='externo_relevante'
        item['editoria']='outros_orgaos_poderes'; item['corporacao']=None
        return
    if v['vinculo']=='ausente':
        excluir(item,'Sem vínculo institucional ou relação externa comprovada.'); return
    # A menção ao governador pode ser só uma formalidade de outro órgão.
    # O emissor Governo/Casa Civil continua reconhecido pela hierarquia.
    instituicoes_vinculo = [padrao for editoria, padrao in INSTITUICOES.items()
                            if editoria != 'governador_casa_civil' or re.search(padrao, hierarquia)]
    if v['vinculo']=='externo_relevante':
        if not any(re.search(p,vinculo) for p in instituicoes_vinculo):
            if not any(re.search(p,sem_acentos(texto_fonte(candidato))) for p in instituicoes_vinculo):
                excluir(item,'R09: órgão externo sem vínculo ou destinação SSP demonstrados na fonte integral.'); return
            raise ErroRelatorio('Relação externa com SSP não comprovada')
        item['editoria']='outros_orgaos_poderes'; item['corporacao']=None
    else:
        correspondencias=[e for e,p in INSTITUICOES.items() if re.search(p,hierarquia)]
        # Cabeçalhos genéricos (Negócios Públicos, Decretos) não apagam a
        # autoridade emissora explícita. Menção incidental continua insuficiente.
        autoridade=re.search(r'superint\w* da policia|governador do estado|partes convenentes|contratante\s*(?::|\(uasg\))|'
                             r'delegado.{0,160}academia de policia',vinculo)
        if autoridade:
            correspondencias=[e for e,p in INSTITUICOES.items() if re.search(p,vinculo)] or correspondencias
        if re.search(r'seguranca publica',hierarquia):
            if re.search(r'comando geral',hierarquia) and re.search(r'cargos de aluno.soldado pm',vinculo):
                correspondencias=['policia_militar']
            elif re.search(r'academia de policia|policiais civis',vinculo):
                correspondencias=['policia_civil']
        if not correspondencias:
            # Fonte de outro órgão precisa explicitar destinação/vínculo, não só cargo.
            if not (any(re.search(p,vinculo) for p in instituicoes_vinculo) and
                    re.search(r'destinad|quadro|integrante|vinculad|pertenc|implanta|constru|instala|'
                              r'fortalecimento da delegacia|para.{0,80}(?:ssp|policia)|a ssp|'
                              r'policia militar.{0,40}deve|beneficio.{0,120}\bpm\b',vinculo)):
                if not any(re.search(p,sem_acentos(texto_fonte(candidato))) for p in instituicoes_vinculo):
                    excluir(item,'R09: órgão externo sem vínculo ou destinação SSP demonstrados na fonte integral.'); return
                raise ErroRelatorio('Vínculo institucional não comprovado; reavalie órgão/destinação')
            # A instituição beneficiária não substitui o órgão emissor externo.
            correspondencias=['outros_orgaos_poderes']
            item['corporacao']=None; v['vinculo']='externo_relevante'
        if item['editoria'] not in correspondencias:
            item['editoria']=correspondencias[0]


def aplicar(item, candidato, config):
    """Valida o enriquecimento da revisão e aplica decisões determinísticas."""
    v=item['avaliacao']
    # Primeiro valida contrato e evidências da decisão. Metadados de publicação
    # só precisam ser comprovados se o item sobreviver à política de exclusão.
    validar_avaliacao(v,candidato,False)
    if not item['incluir']:
        return
    fonte=sem_acentos(v['evidencia_relevancia'])
    fundamento=v['fundamento']
    # Exceções precisam demonstrar relação entre ação e efeito, não tema isolado.
    provas={
        'efetivo_amplo': r'(?:concurso|ingresso|ampliacao).{0,120}(?:cargos|efetivo|vagas)',
        'direito_coletivo': r'(?:decisao|judicial|adicional|direito).{0,200}(?:beneficiarios|delegados|servidores|coletiv)|(?:beneficiarios|delegados).{0,150}(?:decisao|adicional)',
        'norma_ampla': r'(?:norma|resolucao|decreto).{0,160}(?:procedimento|regra|direito|todos)',
        'expansao_servico': r'amplia|expansao|instala|implanta|constru|nova delegacia|interrup|interdit|suspend',
        'capacidade_operacional': r'(?:aquisi|adquir|compra|contratacao|equipamento|manutencao|convenio|firma|receber por doacao).{0,300}(?:forense|pericia|tatic|helicopter|aeronave|operacion|guardas? municipa(?:l|is)|investigacao|instrumentos de menor potencial ofensivo|bombeiros|resgate)',
        'capacitacao': r'curso|formacao|capacitacao',
        'fiscalizacao_relevante': r'interdit|evacuacao|risco.{0,80}(?:escola|hospital|incendio|publico)|(?:ifsp|instituto federal).{0,80}(?:infracao|multa)|(?:infracao|multa).{0,80}(?:ifsp|instituto federal)',
        'processual': r'disciplin|inquerito|sindicancia|corregedoria|\bipm\b|expuls|absolv',
    }
    comprovado=bool(fundamento in provas and re.search(provas[fundamento],fonte))
    if fundamento=='caso_monitorado':
        comprovado=bool(casos_do_candidato(candidato,config))
    # Designações citando um equipamento não são novas aquisições.
    designacao=bool(re.search(r'(?:designa\w*|nomea\w*).{0,180}(?:gestor|gestao|fiscais|fiscalizacao)',
                             sem_acentos(candidato['texto_integral'])))
    # R03 considera o objeto efetivo, não apenas o tipo escolhido pela IA.
    # A classificação "aquisição operacional" não transforma mobiliário de
    # escritório em equipamento estratégico. Exceções materiais continuam abaixo.
    objeto_rotineiro = r'cadeiras? giratorias?|cadeiras? (?:tipo )?presidente|moveis de escritorio|mobiliario de escritorio|papel (?:sulfite|de escritorio)|cartuchos? de tinta|toner'
    suprimento_administrativo = bool(re.search(objeto_rotineiro, sem_acentos(item['resumo']))
        and re.search(objeto_rotineiro, sem_acentos(candidato['texto_integral'])))
    if suprimento_administrativo and fundamento == 'capacidade_operacional':
        comprovado = False
    if (v['tipo_ato']=='designacao_gestor' or designacao) and fundamento=='capacidade_operacional':
        comprovado=bool(re.search(r'(?:amplia|instala|adquire|autoriza aquisicao|interrompe).{0,120}(?:servico|unidade|equipamento|atendimento)',fonte))
    if (v['tipo_ato'] in ROTINAS or designacao or suprimento_administrativo) and (not comprovado or generico(v['motivo_inclusao'])):
        excluir(item,'Rotina sem exceção concreta comprovada.'); return
    if fundamento=='sem_excecao':
        excluir(item,'Ausência de relevância excepcional demonstrada.'); return
    validar_vinculo(item,candidato,v)
    if not item['incluir']: return
    validar_avaliacao(v,candidato,True)
    if not comprovado:
        # O vocabulário das prioridades não é um classificador universal de
        # notícias. Um fato não rotineiro com motivo/evidência permanece na
        # origem; sem prova da classe proposta, nunca ganha destaque por ela.
        # As exceções de rotina acima e todos os fatos continuam obrigatórios.
        if generico(v['motivo_inclusao']):
            excluir(item,'Motivo genérico sem relevância concreta.'); return
        v['fundamento']='outro_fato_relevante'
    # Classes são derivadas do fundamento e alcance, não do número bruto de pessoas.
    classe=classe_prioridade(item)
    sensivel=risco_comprovado(v,candidato,config)
    item['prioridade']='sensivel' if sensivel else ('destaque' if classe in 'ABC' else 'normal')
    if sensivel:
        # A nota publicada usa fato literal, não a opinião proposta pelo modelo.
        evidencia=v['evidencia_sensibilidade']
        observacao=v['motivo_sensibilidade']
        if observacao not in evidencia: observacao=evidencia
        item['impacto']=observacao if (len(observacao)<=config['impacto_max'] and
            sem_acentos(observacao).rstrip('.') not in sem_acentos(item['resumo'])) else None
    elif item['impacto'] and (generico(item['impacto']) or
            item['impacto'] not in candidato['texto_integral'] or item['impacto'] in item['resumo']):
        item['impacto']=None
    if item['prioridade']=='normal': item['impacto']=None


def excluir(item,motivo):
    item.update(incluir=False,resumo='',impacto=None,prioridade='normal',
                tipo_agrupamento=None,numero_processo=None,corporacao=None)
    item['motivo_editorial']=motivo+' '+item['motivo_editorial']


def classe_prioridade(item):
    v=item.get('avaliacao')
    if not v: return 'D'
    classe=CLASSES.get(v['fundamento'],'D')
    if classe=='A' and v['alcance'] not in {'estadual','coletivo'}: return 'C'
    return classe


def ranking(item):
    v=item.get('avaliacao',{})
    return (0 if item.get('_prioridade_operacional') else 1, classe_prioridade(item),
            {'estadual':0,'coletivo':1,'municipal':2,'unidade':3,'individual':4}.get(v.get('alcance'),5),
            {'ampliacao':0,'continuidade':1,'procedimento':2,'oportunidade':3,'nenhum':4}.get(v.get('efeito_servico'),5),
            {'imediata':0,'prazo_explicito':1,'sem_prazo':2}.get(v.get('urgencia'),3),item['id'])


def consolidar(analises, candidatos):
    """Consolida elegíveis antes do topo, preservando IDs e registros de cálculo."""
    por_id={c['id']:c for c in candidatos}; grupos=defaultdict(list)
    for a in analises:
        if not a['incluir']: continue
        v=a.get('avaliacao',{}); tipo=v.get('tipo_ato')
        chave=('individual',a['id'])
        if not a['tipo_agrupamento'] and tipo in NOTIFICACOES and v.get('municipio') and a['corporacao']:
            chave=('notificacoes',a['corporacao'],v['municipio'],tipo,v['estagio'],
                   data_normalizada(v['data_referencia']) if v['data_referencia'] else por_id[a['id']]['data_edicao'],a['editoria'])
        elif not a['tipo_agrupamento'] and tipo=='convenio':
            # Objetos/estágios diferentes nunca compartilham um total.
            objetos={normalizar_texto(i['objeto'] or '') for i in v['instrumentos']}
            chave=('convenios',a['corporacao'],v['estagio'],tuple(sorted(objetos)),a['editoria'])
        elif not a['tipo_agrupamento'] and a.get('_pauta'):
            chave=a['_pauta']
        grupos[chave].append(a)
    resultado=[]
    for chave,membros in sorted(grupos.items(),key=lambda kv:repr(kv[0])):
        membros=sorted(membros,key=ranking); a=copy.deepcopy(membros[0])
        ids=sorted(m['id'] for m in membros)
        fontes=[]
        for ident in ids:
            for fonte in por_id[ident]['fontes']:
                if fonte not in fontes: fontes.append(fonte)
        a['_ids']=ids; a['_fontes']=fontes; a['_contagem']={}
        if chave[0]=='apostilas' and len(membros)>1:
            a['resumo']=(f'Apostilas da Polícia Civil aplicam a decisão do processo {chave[1]} '
                         f'sobre a manutenção do {chave[2]} durante licença de saúde aos beneficiários identificados em cada ato.')
            a['impacto']=None
        if chave[0] in ('edital','curso') and len(membros)>1:
            frases=list(dict.fromkeys(m['resumo'] for m in membros))
            sintese=' '.join(frases)
            if chave[0]=='curso':
                sintese=a['resumo']
            elif len(sintese)>450:
                # Preserva a frase de cada decisão, retirando a introdução ao certame.
                efeitos = [next((s for s in reversed(re.split(r'(?<=\.)\s+', f))
                                 if 'impugn' in sem_acentos(s)), f) for f in frases]
                sintese=' '.join(efeitos)
                if len(sintese)>450:
                    trechos=[re.search(r', (resultando |retificando |alterando |excluindo |determinando )(.+)',s,re.I) for s in efeitos]
                    if all(trechos):
                        efeitos=[m[0].lstrip(', ').rstrip('.') for m in trechos]
                        sintese=f"Impugnações ao pregão {chave[2]} de {por_id[a['id']]['setor']}: decisões " + ' e '.join(efeitos) + '.'
            if len(sintese)>450:
                for m in membros:
                    resultado.append(dict(m,_ids=[m['id']],_fontes=por_id[m['id']]['fontes'],_contagem={}))
                continue
            a['resumo']=sintese
        if chave[0]=='notificacoes' and len(membros)>1:
            quantidade=len(ids); _,corp,cidade,tipo,estagio,data,_=chave
            resultado_ato={'advertencia':'advertência','interdicao':'interdição','cassacao':'cassação'}[tipo]
            a['resumo']=f'{corp}: {quantidade} notificações de {resultado_ato} em {cidade} ({data}).'
            a['impacto']=None
            a['_contagem']={'quantidade':quantidade,'unidade_contagem':'notificações','chave_agrupamento':chave}
        elif chave[0]=='convenios':
            registros=[dict(i,publicacao=m['id']) for m in membros for i in m['avaliacao']['instrumentos']]
            identificados={normalizar_processo(i['identificador']) for i in registros if i['identificador']}
            # Um identificador contraditório não comprova instrumento único.
            for ident in identificados:
                dados={(i['municipio'],i['objeto']) for i in registros if i['identificador'] and normalizar_processo(i['identificador'])==ident}
                if len(dados)>1: raise ErroRelatorio('Instrumento com município/objeto contraditório')
            n=len(identificados) if registros and all(i['identificador'] for i in registros) else None
            cidades={normalizar_texto(i['municipio']) for i in registros if i['municipio']}
            nc=len(cidades) if registros and all(i['municipio'] for i in registros) else None
            objetos=chave[3]; objeto=objetos[0] if len(objetos)==1 else ''
            verbo={'firmado':'firma','autorizado':'autoriza','proposto':'propõe','em_andamento':'publica'}.get(chave[2],'publica')
            quant=f'{n} convênio' + ('s' if n!=1 else '') if n is not None else 'convênios'
            municipios=f'{nc} município'+('s' if nc!=1 else '') if n is not None and nc is not None else 'municípios'
            # Objeto literal pode começar com "Transferência..."; evita inventar
            # um infinitivo ou reescrever a finalidade em código.
            finalidade=re.search(r'\bpara (.+?)\.?$',a['resumo'])
            complemento=f" para {finalidade[1].rstrip('.')}." if finalidade else (f': {objeto}.' if objeto else '.')
            emissor = a['corporacao'] or por_id[a['id']].get('orgao') or 'Órgão responsável'
            a['resumo']=f"{emissor} {verbo} {quant} com {municipios}" + complemento
            a['impacto']=None
            a['_contagem']={'quantidade_instrumentos':n,'quantidade_municipios':nc,
                            'instrumentos':registros,'chave_agrupamento':chave}
        resultado.append(a)
    return sorted(resultado,key=ranking)
