"""Segmentação de atos do perfil com base na tipografia do PDF."""
import re

import pandas as pd
from bs4 import BeautifulSoup


def tabular_dados_rj(dou_text: str) -> pd.DataFrame:
    """
    Processa o texto extraído do PDF do DOERJ e o transforma em um DataFrame estruturado,
    usando a lógica de "título como âncora" para maior robustez.
    """
    if not dou_text:
        return pd.DataFrame()

    # --- DEFINIÇÕES E FUNÇÕES AUXILIARES ---
    tipos_de_decisao = [
        
    "Despachos do Presidente da República",
    "Ação Direta de Inconstitucionalidade e Ação Declaratória de Constitucionalidade",
    "Acórdão",
    "Acordo Coletivo de Trabalho",
    "Ajuste",
    "Alvará",
    "Aresto",
    "Ata",
    "Ato",
    "Ato Complementar",
    "Ato Concessório",
    "Ato Declaratório",
    "Ato Declaratório Conjunto",
    "Ato Normativo",
    "Ato Regimental",
    "Ato Regulamentar",
    "Auto de Infração",
    "Autorização",
    "Aviso",
    "Aviso aos Acionistas",
    "Aviso de Adiamento",
    "Aviso de Adjudicação",
    "Aviso de Alienação",
    "Aviso de Alteração",
    "Aviso de Alteração de Resultado de Habilitação",
    "Aviso de Anulação",
    "Aviso de Audiência Pública",
    "Aviso de Cadastramento",
    "Aviso de Cancelamento",
    "Aviso de Cancelamento de Termo Aditivo",
    "Aviso de Chamamento Público",
    "Aviso de Coleta de Preços",
    "Aviso de Consulta Pública",
    "Aviso de Convalidação",
    "Aviso de Credenciamento",
    "Aviso de Dispensa de Licitação",
    "Aviso de Eleição",
    "Aviso de Extravio",
    "Aviso de Fato Relevante",
    "Aviso de Habilitação",
    "Aviso de Homologação",
    "Aviso de Homologação e Adjudicação",
    "Aviso de Índice Técnico",
    "Aviso de Inexigibilidade de Licitação",
    "Aviso de Julgamento",
    "Aviso de Licença",
    "Aviso de Licitação",
    "Aviso de Licitação-Concorrência",
    "Aviso de Licitação-Convite",
    "Aviso de Licitação Deserta",
    "Aviso de Licitação-Leilão",
    "Aviso de Licitação-Pregão",
    "Aviso de Licitação-RDC Eletrônico",
    "Aviso de Licitação-RDC Presencial",
    "Aviso de Licitação-Registro de Preços",
    "Aviso de Licitação-Tomada de Preços",
    "Aviso de Nota Técnica",
    "Aviso de Padronização",
    "Aviso de Penalidade",
    "Aviso de Preços Registrados",
    "Aviso de Pré-Qualificação",
    "Aviso de Processo Seletivo",
    "Aviso de Proposta Comercial",
    "Aviso de Proposta Técnica",
    "Aviso de Prorrogação",
    "Aviso de Reabertura de Prazo",
    "Aviso de Registro de Chapas",
    "Aviso de Registro de Diplomas",
    "Aviso de Registro de Preços",
    "Aviso de Relação de Compras",
    "Aviso de Rescisão",
    "Aviso de Retificação",
    "Aviso de Revogação",
    "Aviso de Seleção",
    "Aviso de Serviço e Compra",
    "Aviso de Sorteio",
    "Aviso de Suspensão",
    "Aviso de Tomada de Subsídios",
    "Balancete",
    "Balancete Financeiro",
    "Balancete Patrimonial e Financeiro",
    "Balanço Patrimonial",
    "Balanço Social",
    "Certidão",
    "Circular",
    "Comunicado",
    "Consulta Pública",
    "Contrato de Gestão",
    "Convênio",
    "Decisão",
    "Decreto",
    "Decreto de Pessoal",
    "Decreto Legislativo",
    "Decreto não numerado",
    "Decreto numerado",
    "Deliberação",
    "Demonstração Contábil",
    "Despacho",
    "Despacho Interministerial",
    "Edital",
    "Edital da Justiça Gratuita (Art. 32 Portaria 268/2009-IN)",
    "Edital de Citação",
    "Edital de Concurso Público",
    "Edital de Convocação",
    "Edital de Credenciamento",
    "Edital de Intimação",
    "Edital de Leilão",
    "Edital de Notificação",
    "Edital de Processo Seletivo",
    "Edital de Vestibular",
    "Emenda",
    "Emenda Constitucional",
    "Estatuto",
    "Extrato",
    "Extrato da Ata",
    "Extrato de Acordo de Cooperação",
    "Extrato de Acordo de Cooperação Federativa",
    "Extrato de Acordo de Cooperação Técnica",
    "Extrato de Adesão",
    "Extrato de Ajuste",
    "Extrato de Apostilamento",
    "Extrato de Autorização de Fornecimento de Material",
    "Extrato de Autorização de Serviço",
    "Extrato de Autorização de Uso",
    "Extrato de Carta Contrato",
    "Extrato de Carta Reversal",
    "Extrato de Cessão",
    "Extrato de Cessão de Uso",
    "Extrato de Comodato",
    "Extrato de Compromisso",
    "Extrato de Concessão de Uso",
    "Extrato de Contrato",
    "Extrato de Convênio",
    "Extrato de Cooperação Mútua",
    "Extrato de Credenciamento",
    "Extrato de Denúncia",
    "Extrato de Depósito",
    "Extrato de Dispensa de Chamamento Público",
    "Extrato de Dispensa de Licitação",
    "Extrato de Distrato",
    "Extrato de Doação",
    "Extrato de Escritura de Compra e Venda",
    "Extrato de Extinção (Lei nº 8.745 - contratação temporária)",
    "Extrato de Fornecimento",
    "Extrato de Inexigibilidade de Licitação",
    "Extrato de Instrumento Convocatório",
    "Extrato de Instrumentos Contratuais",
    "Extrato de Memorando de Entendimento",
    "Extrato de Nota de Empenho",
    "Extrato de Ordem de Compra",
    "Extrato de Ordem de Execução de Serviço",
    "Extrato de Ordem de Fornecimento",
    "Extrato de Parceria",
    "Extrato de Parecer Técnico",
    "Extrato de Permissão de Uso",
    "Extrato de Permuta",
    "Extrato de Prorrogação de Ofício",
    "Extrato de Protocolo de Cooperação",
    "Extrato de Protocolo de Intenção",
    "Extrato de Recolhimento",
    "Extrato de Reconhecimento",
    "Extrato de Reconhecimento de Dívida",
    "Extrato de Registro de Preços",
    "Extrato de Rerratificação",
    "Extrato de Rescisão",
    "Extrato de Rescisão Contratual",
    "Extrato de Resilição",
    "Extrato de Sub-rogação",
    "Extrato de Termo Aditivo",
    "Extrato de Termo de Ajustamento de Conduta",
    "Extrato de Termo de Cooperação Técnica",
    "Extrato de Termo de Entrega",
    "Extrato de Termo de Execução de Projeto",
    "Extrato de Termo de Execução Descentralizada",
    "Extrato de Termo de Fomento",
    "Extrato de Termo de Ocupação de Imóvel",
    "Extrato de Termo de Parceria",
    "Extrato de Transferência de Posse",
    "Extrato Prévio",
    "Fato Relevante",
    "Instrução",
    "Instrução Normativa",
    "Instrução Normativa Conjunta",
    "Lei",
    "Lei Complementar",
    "Lista de Antiguidade",
    "Medida Provisória",
    "Memorando de Entendimento",
    "Mensagem",
    "Norma Complementar",
    "Ofício circular",
    "Ordem de Serviço",
    "Orientação Normativa",
    "Pacto",
    "Parecer Normativo",
    "Pauta",
    "Portaria",
    "Portaria Conjunta",
    "Portaria Intergovernamental",
    "Portaria Interministerial",
    "Processo Disciplinar",
    "Proposta Orçamentária",
    "Protocolo",
    "Protocolo de Intenções",
    "Provimento",
    "Ratificação",
    "Recomendação",
    "Recurso Disciplinar",
    "Relatórios",
    "Republicação",
    "Resolução",
    "Resolução do Senado Federal",
    "Resultado de Análise",
    "Resultado de Avaliação Técnica",
    "Resultado de Cadastramento",
    "Resultado de Concurso Público",
    "Resultado de Eleição",
    "Resultado de Habilitação",
    "Resultado de Índice Técnico",
    "Resultado de Julgamento",
    "Resultado de Julgamento de Licitação",
    "Resultado de Leilão",
    "Resultado de Proposta Técnica",
    "Resultado de Qualificação",
    "Retificação",
    "Retificação (de Edital)",
    "Solução de Consulta",
    "Súmula",
    "Súmula Administrativa",
    "Termo de Autorização",
    "Termo de Liberação de Operação" 
    ]
    termos_exclusao = ["ONDE SE LÊ:", "LEIA-SE:"]

    def parse_span_attributes(span_tag):
        attrs = {}
        font_match = re.search(r'font="([^"]+)"', span_tag)
        size_match = re.search(r'size="([\d\.~]+)"', span_tag)
        bold_match = re.search(r'bold="([^"]+)"', span_tag)
        text_match = re.search(r'>(.*?)</span>', span_tag, re.DOTALL)
        attrs['font'] = font_match.group(1) if font_match else None
        try:
            size_value = size_match.group(1).replace('~', '') if size_match else '0'
            attrs['size'] = float(size_value)
        except (ValueError, AttributeError):
            attrs['size'] = 0.0
        attrs['bold'] = bold_match.group(1).lower() == 'true' if bold_match else False
        attrs['text'] = text_match.group(1).strip() if text_match else ''
        return attrs

    def is_close(a, b, rel_tol=0.15):
        return abs(a - b) <= rel_tol

    def get_element_type(attrs):
        font = attrs.get('font', '')
        size = attrs.get('size', 0)
        bold = attrs.get('bold', False)
        if 'GalliardITCbyBT-Bold' in font and (is_close(size, 11.955) or is_close(size, 9.962)) and bold:
            return 'Órgão'
        if 'Arial-BoldMT' in font and is_close(size, 6.973) and bold:
            return 'Potencial_Cabecalho'
        return 'Texto_Generico'

    def is_valid_decision_title(text, decision_types, exclusion_list):
        if not text: return False
        normalized_text = re.sub(r'\s+', '', text).upper()
        for term in exclusion_list:
            if normalized_text == re.sub(r'\s+', '', term).upper(): return False
        for dtype in decision_types:
            normalized_dtype = re.sub(r'\s+', '', dtype).upper()
            if normalized_text.startswith(normalized_dtype): return True
        return False

    # --- LÓGICA PRINCIPAL DA TABULAÇÃO ---
    soup = BeautifulSoup(f"<div>{dou_text}</div>", 'html.parser')
    spans = [str(span) for span in soup.find_all('span')]

    dados = []
    decisao_atual = {}
    orgao_atual = None
    cabecalho_buffer = []

    def salvar_decisao_anterior():
        nonlocal dados, decisao_atual
        if decisao_atual and 'Nome_decisao' in decisao_atual and decisao_atual.get('Nome_decisao'):
            decisao_atual.setdefault('Texto', '')
            decisao_atual['Nome_decisao'] = " ".join(decisao_atual['Nome_decisao'].split())
            decisao_atual['Texto'] = " ".join(decisao_atual['Texto'].split())
            dados.append(decisao_atual.copy())
            
    def processar_cabecalho_buffer():
        nonlocal decisao_atual, orgao_atual, cabecalho_buffer
        if not cabecalho_buffer:
            return

        ponto_divisao_hierarquia = len(cabecalho_buffer)
        for i in range(len(cabecalho_buffer), 0, -1):
            texto_teste = " ".join(cabecalho_buffer[i-1:])
            if is_valid_decision_title(texto_teste, tipos_de_decisao, termos_exclusao):
                ponto_divisao_hierarquia = i - 1
                break
        
        itens_hierarquia = cabecalho_buffer[:ponto_divisao_hierarquia]
        itens_potenciais = cabecalho_buffer[ponto_divisao_hierarquia:]
        
        hierarquia_local = {'Órgão': orgao_atual, 'SETOR-ÓRGÃO': None, 'ÁREA-SETOR-ÓRGÃO': None}
        if itens_hierarquia:
            hierarquia_local['SETOR-ÓRGÃO'] = itens_hierarquia.pop(0)
            if itens_hierarquia:
                hierarquia_local['ÁREA-SETOR-ÓRGÃO'] = " ".join(itens_hierarquia)

        if itens_potenciais:
            salvar_decisao_anterior()
            decisao_atual = hierarquia_local
            
            nome_decisao_final, texto_decisao_final = [], []
            encontrou_inicio_texto = False
            for item in itens_potenciais:
                if not is_valid_decision_title(item, tipos_de_decisao, termos_exclusao):
                    encontrou_inicio_texto = True
                if encontrou_inicio_texto:
                    texto_decisao_final.append(item)
                else:
                    nome_decisao_final.append(item)
            
            decisao_atual['Nome_decisao'] = " ".join(nome_decisao_final)
            decisao_atual['Texto'] = " ".join(texto_decisao_final)
        
        cabecalho_buffer.clear()

    for span_tag in spans:
        attrs = parse_span_attributes(span_tag)
        texto = attrs['text']
        if not texto: continue

        tipo_elemento = get_element_type(attrs)

        if tipo_elemento == 'Órgão':
            processar_cabecalho_buffer()
            salvar_decisao_anterior()
            decisao_atual = {}
            orgao_atual = texto
            continue
        
        if tipo_elemento == 'Potencial_Cabecalho':
            cabecalho_buffer.append(texto)
        
        elif tipo_elemento == 'Texto_Generico':
            processar_cabecalho_buffer()
            if 'Nome_decisao' in decisao_atual:
                decisao_atual['Texto'] += (' ' + texto) if decisao_atual.get('Texto') else texto

    processar_cabecalho_buffer()
    salvar_decisao_anterior()
    
    df = pd.DataFrame(dados)
    colunas_finais = ['Órgão', 'SETOR-ÓRGÃO', 'ÁREA-SETOR-ÓRGÃO', 'Nome_decisao', 'Texto']
    for col in colunas_finais:
        if col not in df.columns: df[col] = None
    
    return df[colunas_finais]
