"""Prévia offline: decisões de IA simuladas, corpus sintético + amostra oficial local.

Não reconstitui a edição inteira nem testa a qualidade de respostas novas do Gemini.
Não importa o entrypoint, não consulta rede e não tem acesso a SMTP.
"""
import argparse
import copy
import hashlib
import html
import json
import re
from pathlib import Path
from unittest.mock import patch

from fixtures_complementar import corpus, avaliacao, resposta_revisao
from test_relatorio import analise
import relatorio_ssp as r
from selecao_editorial import revisar_selecao


REAIS = {
    'concurso':'9ab62ab2b5a5b6aa4ac04f8b6fa0f0b3aaa3eba39b3f4af04f65409a00f833f4',
    'curso':'e6c2247b50f91db4127ade3e0d9a6228c1b602f74ed47e908d8e2ce0728fedca',
    'forense':'12807449fa2654e284f88492e96e8a4cd9c9e906b62f9435f6967f2210f1d7be',
    'coletivo':'95017c7f182c9b3ad9b760ba08ff8f97bc18f5dee47a531f1b8470c36b1bf324',
    'imovel':'8d72a1b7d7f1fd14ef3f9a927c6d9b106b5c71a9bb9d80f39b7735cb5eb7b9da',
    'convenios':'a75756fc94622700d6e177df2d6ae44f28eee9d8bb5cf911ee7fdcb9f9722235',
    'gestor109':'e5c2da1a7792a36a6ab117cc0d62bb9e6db7c964e1fde03fb99c9460160639c6',
    'gestor172':'47d697a0968a7e484718d1b10327ce4fc018066fd93155c747b8fcd5c4b22983',
    'cofres':'b71cac652498ad987d1951f26e4e4560c8d5ac619c7ee8f54ddd720d57f231ac',
    'unicamp':'eb11f8a3cfa62b3305d6fd8ef965c1ddd8375742e7f62aa06cd18fea24ae7c45',
}


def carregar_amostra(pasta):
    dados=json.loads((pasta/'candidatos.json').read_text(encoding='utf-8'))
    por_id={c['id']:c for c in dados}
    # Prova dos PDFs locais; não usa o boletim recebido como fonte factual.
    manifesto=json.loads((pasta/'resultado.json').read_text(encoding='utf-8'))
    for pdf in manifesto['pdfs']:
        with (pasta/pdf['arquivo']).open('rb') as f:
            assert hashlib.file_digest(f,'sha256').hexdigest()==pdf['sha256']
    cs=[copy.deepcopy(por_id[i]) for i in REAIS.values()]
    cs += [copy.deepcopy(c) for c in dados if 'BOMBEIROS - PRESIDENTE PRUDENTE' in (c['setor'] or '')]
    aa=[]
    for c in cs:
        texto=c['texto_integral']; nome=next((k for k,v in REAIS.items() if v==c['id']),'advertencia')
        v=avaliacao(c,evidencia_vinculo=c['orgao'],alcance='unidade',efeito_servico='nenhum')
        a=analise(c,resumo='Publicação administrativa.',corporacao=None,editoria='outros_orgaos_poderes')
        if nome=='concurso':
            a.update(resumo='PM homologa concurso para 2.200 cargos de Aluno-Soldado.',corporacao='PM',editoria='policia_militar')
            v.update(tipo_ato='concurso',estagio='homologado',fundamento='efetivo_amplo',alcance='coletivo',
                     efeito_servico='oportunidade',evidencia_vinculo='cargos de Aluno-Soldado PM')
        elif nome=='curso':
            a.update(resumo='Academia da Polícia Civil abre inscrições para curso de criptoativos com 25 vagas.',corporacao='PC',editoria='policia_civil')
            v.update(tipo_ato='curso',estagio='aberto',fundamento='capacitacao',efeito_servico='oportunidade',evidencia_vinculo='Academia de Polícia')
        elif nome=='forense':
            a.update(resumo='Polícia Técnico-Científica autoriza aquisição de tecnologia para análise forense de vítimas de crimes sexuais.',corporacao='PTC',editoria='policia_tecnico_cientifica_bombeiros')
            v.update(tipo_ato='aquisicao',estagio='autorizado',fundamento='capacidade_operacional',efeito_servico='ampliacao',
                     evidencia_vinculo='O Superintendente da Polícia Técnico-Científica')
        elif nome=='coletivo':
            a.update(resumo='Polícia Civil cumpre decisão judicial que assegura a 639 beneficiários aposentadoria na última classe alcançada, sem exigir cinco anos de permanência nela.',corporacao='PC',editoria='policia_civil')
            v.update(tipo_ato='decisao_coletiva',estagio='decidido',fundamento='direito_coletivo',alcance='coletivo',efeito_servico='procedimento')
        elif nome=='imovel':
            a.update(resumo='Governo autoriza concessão de imóvel em Itapevi à SSP, por 30 anos, para instalação de uma delegacia.',corporacao='SSP',editoria='governador_casa_civil')
            v.update(tipo_ato='expansao',estagio='autorizado',fundamento='expansao_servico',alcance='municipal',efeito_servico='ampliacao',
                     evidencia_vinculo='O GOVERNADOR DO ESTADO DE SÃO PAULO')
        elif nome=='convenios':
            a.update(resumo='SSP firma convênios com municípios para aquisição de material bélico, veículos, câmeras e uniformes operacionais.',corporacao='SSP',editoria='ssp_gabinete')
            instrumentos=[]
            for trecho in re.split(r'(?=Convênio GSSP/)',texto)[1:]:
                ident=re.search(r'Convênio (\S+)',trecho)[1]
                municipio=re.search(r'e o Município de ([^.]+)\.',trecho)[1]
                objeto=re.search(r'Objeto: (.+?) Valor:',trecho)[1].rstrip('.')
                instrumentos.append(dict(identificador=ident,municipio=municipio,objeto=objeto,evidencia=trecho))
            assert len(instrumentos)==8 and len({i['municipio'] for i in instrumentos})==7
            v.update(tipo_ato='convenio',estagio='firmado',fundamento='capacidade_operacional',efeito_servico='ampliacao',
                     evidencia_vinculo=re.search(r'Partes Convenentes: .+?São Sebastião\.',texto)[0],instrumentos=instrumentos)
        else:
            tipo='designacao_gestor' if nome.startswith('gestor') else 'suprimentos' if nome=='cofres' else 'concurso' if nome=='unicamp' else 'advertencia'
            v.update(tipo_ato=tipo,fundamento='sem_excecao',motivo_inclusao='Ausência de exceção ou vínculo comprovado na amostra.')
            if nome=='unicamp': v.update(vinculo='ausente',evidencia_vinculo='UNIVERSIDADE ESTADUAL DE CAMPINAS')
        v['motivo_inclusao']='Avaliação manual de regressão: '+nome+'. '+v['motivo_inclusao']
        a['avaliacao']=v
        aa.append(a)
    return cs,aa


def executar(cs,aa):
    config=r.carregar_config(); esperado={a['id']:(c,a) for c,a in zip(cs,aa)}
    # Retira somente enriquecimento da entrada preliminar; modelo simulado devolve
    # a decisão revisada. Exercita a interface real de revisão e a validação.
    preliminares=[{k:v for k,v in a.items() if k!='avaliacao'} for a in aa]
    def gerar(prompt,**kw):
        regs=json.JSONDecoder().raw_decode(prompt.split('REVISÃO — DADOS\n')[1])[0]
        return r.serializar([resposta_revisao(*esperado[c['id']]) for c in regs])
    saida=revisar_selecao(cs,preliminares,gerar,config)
    boletim=r.montar_boletim(cs,saida,'2026-11-17',config)
    publicados=[ident for itens in boletim['secoes'].values() for i in itens for ident in i['ids_membros']]
    assert len(publicados)==len(set(publicados))
    assert set(publicados)=={a['id'] for a in saida if a['incluir']}
    return saida,boletim


def salvar(pasta,nome,cs,aa,descricao):
    saida,b=executar(cs,aa);config=r.carregar_config();texto,pagina=r.renderizar(b,config)
    aviso='Prévia de regressão — '+descricao+' IA simulada; nenhum envio. Não é reconstrução integral da edição.'
    pagina=pagina.replace('<h1>',f'<p>{html.escape(aviso)}</p><h1>',1)
    md=['# Prévia de regressão SSP — 17/11/2026','',aviso,'']
    nomes={'destaques':'Destaques do dia','sensiveis':'Pontos sensíveis','processos':'Expulsões e processos',**config['editorias']}
    for secao,itens in b['secoes'].items():
        if not itens: continue
        md.extend(['## '+nomes[secao],''])
        for item in itens:
            sintese=html.escape(item['resumo'])
            if item['impacto']: sintese+=' '+('Atenção: ' if secao=='sensiveis' else '')+html.escape(item['impacto'])
            sintese=re.sub(r'([\[\]*_`])',r'\\\1',sintese)
            links=' · '.join(f'[{rotulo}]({url})' for url,rotulo in r.destinos(item['fontes'],config))
            md.append('- '+sintese+' '+links)
        md.append('')
    pasta.mkdir(parents=True,exist_ok=True)
    (pasta/(nome+'.html')).write_text(pagina,encoding='utf-8')
    (pasta/(nome+'.md')).write_text('\n'.join(md),encoding='utf-8')
    (pasta/(nome+'.json')).write_text(json.dumps({'descricao':aviso,'analises':saida,'boletim':b},ensure_ascii=False,indent=2),encoding='utf-8')
    print(nome,':',len(cs),'candidatos,',sum(a['incluir'] for a in saida),'incluídos;',sum(map(len,b['secoes'].values())),'tópicos')
    return saida,b


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--corpus',type=Path)
    parser.add_argument('--saida',type=Path,default=Path(__file__).resolve().parents[1]/'dev/desempenho/complementar-20261118')
    args=parser.parse_args()
    with patch('socket.socket.connect',side_effect=AssertionError('Rede proibida')):
        salvar(args.saida,'previa-sintetica',*corpus(),'Atos sintéticos explicitamente identificados.')
        if args.corpus:
            salvar(args.saida,'previa-amostra-oficial',*carregar_amostra(args.corpus),
                   'Amostra de registros oficiais preservados de 17/11, PDFs conferidos por SHA-256; decisões editoriais manuais de teste.')


if __name__=='__main__': main()
