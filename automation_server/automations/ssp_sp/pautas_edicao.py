"""Decisões da edição completa, entre a classificação dos atos e o ranking."""
import re

from politica_editorial import excluir
from relatorio_ssp import casos_do_candidato, normalizar_processo, sem_acentos


def preparar_edicao(analises, candidatos, config):
    por_id = {c['id']: c for c in candidatos}
    for item in analises:
        if not item['incluir']:
            continue
        c = por_id[item['id']]
        v = item.get('avaliacao', {})
        ev = sem_acentos(item['evidencia'])
        setor = sem_acentos(c['setor'] or '')
        titulo = sem_acentos(c['decisao'] or '')
        resumo = sem_acentos(item['resumo'])
        protegido = item['prioridade'] == 'sensivel' or casos_do_candidato(c, config)
        material = re.search(r'(?:altera|amplia|suspende|interrompe).{0,35}(?:horario de atendimento|atendimento ao publico)|(?:instalacao|implantacao|fechamento) de (?:uma )?(?:nova )?(?:unidade|delegacia)|nova operacao', ev)
        rotina = None
        if re.search(r'concluintes|concluiram com aproveitamento', titulo+' '+ev):
            rotina = 'Lista ordinária de concluintes'
        elif 'reajust' in ev and re.search(r'indice|reajuste contratual|reajuste de preco|reajuste do valor', ev):
            rotina = 'Reajuste contratual ordinário'
        elif 'afastamento' in ev and re.search(r'congresso|viagem|retifica|participar', resumo):
            rotina = 'Afastamento individual ou viagem'
        elif ('evento' in resumo and re.search(r'(?:condicao de |podera |devera )solicitar apoio', resumo)):
            rotina = 'Apoio policial apenas facultativo'
        elif 'locacao' in resumo and ('imovel' in resumo or 'setor de financas' in resumo):
            rotina = 'Locação administrativa sem mudança comprovada'
        if rotina and not protegido and not material:
            excluir(item, rotina + '.')
            continue

        # Posição editorial segue o destinatário da ação. O emissor fica na fonte.
        if re.search(r'nomea|nomei', resumo) and re.search(r'alunos?[- ]soldados?', ev):
            item['editoria'] = 'policia_militar'
            item['_prioridade_operacional'] = True
            item['resumo'] = re.sub(r', reforçando o efetivo[^.]*', '', item['resumo'], flags=re.I)
        elif 'utilidade publica' in resumo and re.search(r'base|delegacia|quartel', resumo) and 'desapropria' in ev:
            item['_prioridade_operacional'] = True
        elif ('curso' in resumo and re.search(r'academia de policia|acadepol|delegado de policia', ev)
              and item['editoria'] == 'ssp_gabinete'):
            item['editoria'] = 'policia_civil'
        elif (item['editoria']=='ssp_gabinete' and re.search(r'prisao|condenad', resumo)
              and re.search(r'policial militar|policia militar|\bpm\b', resumo)
              and re.search(r'policial militar|policia militar|\bpm\b', ev+' '+setor+' '+titulo)):
            item['editoria']='policia_militar'
        elif item['editoria'] == 'ssp_gabinete' and item['corporacao'] in ('PM','PC','CB','PTC'):
            item['editoria'] = {'PM':'policia_militar','PC':'policia_civil',
                                'CB':'policia_tecnico_cientifica_bombeiros','PTC':'policia_tecnico_cientifica_bombeiros'}[item['corporacao']]
        if item.get('_prioridade_operacional') and item['prioridade'] != 'sensivel':
            item['prioridade'] = 'destaque'
        if 'adicional' in resumo and re.search(r'licenca|tratamento de saude', resumo) and re.search(r'supress|suprim|manutenc|mant', resumo):
            item['_questao'] = 'manutencao de adicional em licenca'
            if item['editoria'] == 'ssp_gabinete' and 'delegad' in ev:
                item['editoria'] = 'policia_civil'
            corpo = sem_acentos(c['texto_integral'])
            processos = set(re.findall(r'(?<!\d)\d{7}-\s*\d{2}\.\d{4}\.\d\.\d{2}\.\d{4}(?!\d)', corpo))
            beneficio = re.search(r'adicional por direcao de atividade policial|\badpj\b|adicional por tempo de servico', corpo)
            if re.search(r'\b(?:uma? delegad[oa]|a delegada|ao delegado)\b', resumo) and not protegido and 'apostil' in titulo:
                excluir(item, 'Apostilamento individual sem novo efeito coletivo comprovado.')
                continue
            if len(processos)==1 and beneficio and 'apostil' in titulo and 'delegad' in corpo:
                nome = 'adicional por tempo de serviço' if 'tempo' in beneficio[0] else 'ADPJ'
                item['_pauta'] = ('apostilas', normalizar_processo(next(iter(processos))), nome,
                                   'manutenção durante licença', v.get('estagio'), c['data_edicao'])
                item['editoria'] = 'policia_civil'
            elif v.get('alcance') == 'individual' and not protegido:
                excluir(item, 'Vantagem pessoal sem alcance coletivo demonstrado.')
                continue
        item['resumo'] = re.sub(r', garantindo a continuidade (?:do serviço|dos serviços)[^.]*\.', '.', item['resumo'], flags=re.I)
        item['resumo'] = re.sub(r', visando fortalecer a participação democrática[^.]*\.', '.', item['resumo'], flags=re.I)
        if ('bonificacao por resultados' in resumo and re.search(r'\b(?:um servidor|um carcereiro|uma escriva)\b', resumo)
                and not protegido):
            excluir(item, 'Tributação individual de vantagem sem novo efeito coletivo documentado.')
            continue
        if (not protegido and re.search(r'alegacoes finais|audiencia.{0,70}redesignada|autos.{0,30}vistas', resumo)
                and re.search(r'sindicancia|disciplinar', ev)):
            if item['corporacao'] in ('PC','PM','CB','PTC'):
                item.update(tipo_agrupamento='movimentacao_processual', prioridade='normal',impacto=None)
        if 'reuniao ordinaria' in ev and 'finalidade de apreciar pauta' in ev and 'realizou reuniao' in resumo:
            item['resumo'] = re.sub('realizou reunião', 'convocou reunião', item['resumo'], flags=re.I)
        # Oferta exige turma e identidade do curso, edital exige número e órgão.
        turma = re.search(r'\b(?:turma\s*|t)(\d+\s*/\s*\d{4})', ev)
        if turma and re.search(r'abert[au]|inscri', resumo) and 'curso' in resumo:
            curso = re.search(r'(?:\b|(?<=\bo))curso de (.+?)(?=\s*[-–,;.]|\s+turma\b)', ev)
            if curso:
                item['_pauta'] = ('curso', setor, curso[1], normalizar_processo(turma[1]), v.get('estagio'), c['data_edicao'])
                if 'turma' not in resumo:
                    prefixo = f'Turma {normalizar_processo(turma[1])}. '
                    if len(prefixo + item['resumo'])<=450:
                        item['resumo']=prefixo+item['resumo']
        edital = re.search(r'pregao eletronico\s*(?:n[°ºo.]*)?\s*([\d]+[-\s]+[\d]+/\d{4})', titulo)
        if edital and setor and 'impugna' in ev and 'impugn' in resumo:
            item['_pauta'] = ('edital', setor, normalizar_processo(edital[1]), 'impugnacao', c['data_edicao'])
