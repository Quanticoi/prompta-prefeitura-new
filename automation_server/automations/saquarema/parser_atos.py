"""Segmentação de atos do perfil com base na tipografia do PDF."""
import re

import pandas as pd
from bs4 import BeautifulSoup


TIPOS_DE_DECISAO = [
    "Decreto", "Portaria", "Lei", "Lei Complementar", "Resolução",
    "Edital", "Instrução Normativa", "Ato", "Despacho", "Aviso",
    "Comunicado", "Extrato de Contrato", "Extrato de Convênio",
    "Extrato de Aditivo", "Extrato", "Errata", "Retificação",
    "Homologação", "Adjudicação", "Pregão", "Tomada de Preço",
    "Concorrência", "Dispensa de Licitação", "Inexigibilidade",
    "Ata de Registro de Preço", "Resultado de Julgamento",
    "Termo de Ratificação", "Termo de Homologação",
]


TERMOS_EXCLUSAO = ["ONDE SE LÊ:", "LEIA-SE:"]


def tabular_dados_saquarema(dou_text: str) -> pd.DataFrame:
    """
    Processa o texto formatado do PDF e estrutura em um DataFrame
    com colunas: Órgão, SETOR-ÓRGÃO, Nome_decisao, Texto.
    """
    if not dou_text:
        return pd.DataFrame()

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

    def is_close(a, b, rel_tol=0.2):
        return abs(a - b) <= rel_tol * max(abs(a), abs(b), 1)

    def get_element_type(attrs):
        """Classifica elemento com base em fonte, tamanho e negrito."""
        font = attrs.get('font', '') or ''
        size = attrs.get('size', 0)
        bold = attrs.get('bold', False)
        # Órgão/Seção: texto em negrito com fonte grande (>= 11pt)
        if bold and size >= 11.0:
            return 'Órgão'
        # Cabeçalho/título de decisão: negrito com fonte média (7-11pt)
        if bold and 7.0 <= size < 11.0:
            return 'Potencial_Cabecalho'
        return 'Texto_Generico'

    def is_valid_decision_title(text, decision_types, exclusion_list):
        if not text:
            return False
        normalized_text = re.sub(r'\s+', '', text).upper()
        for term in exclusion_list:
            if normalized_text == re.sub(r'\s+', '', term).upper():
                return False
        for dtype in decision_types:
            normalized_dtype = re.sub(r'\s+', '', dtype).upper()
            if normalized_text.startswith(normalized_dtype):
                return True
        return False

    # --- LÓGICA PRINCIPAL ---
    soup = BeautifulSoup(f"<div>{dou_text}</div>", 'html.parser')
    spans = [str(span) for span in soup.find_all('span')]

    dados = []
    decisao_atual = {}
    orgao_atual = None
    setor_atual = None
    cabecalho_buffer = []

    def salvar_decisao_anterior():
        nonlocal dados, decisao_atual
        if decisao_atual and 'Nome_decisao' in decisao_atual and decisao_atual.get('Nome_decisao'):
            decisao_atual.setdefault('Texto', '')
            decisao_atual['Nome_decisao'] = " ".join(decisao_atual['Nome_decisao'].split())
            decisao_atual['Texto'] = " ".join(decisao_atual['Texto'].split())
            dados.append(decisao_atual.copy())

    def processar_cabecalho_buffer():
        nonlocal decisao_atual, orgao_atual, setor_atual, cabecalho_buffer
        if not cabecalho_buffer:
            return

        ponto_divisao = len(cabecalho_buffer)
        for i in range(len(cabecalho_buffer), 0, -1):
            texto_teste = " ".join(cabecalho_buffer[i-1:])
            if is_valid_decision_title(texto_teste, TIPOS_DE_DECISAO, TERMOS_EXCLUSAO):
                ponto_divisao = i - 1
                break

        itens_hierarquia = cabecalho_buffer[:ponto_divisao]
        itens_potenciais = cabecalho_buffer[ponto_divisao:]

        hierarquia = {'Órgão': orgao_atual, 'SETOR-ÓRGÃO': setor_atual}
        if itens_hierarquia:
            hierarquia['SETOR-ÓRGÃO'] = " ".join(itens_hierarquia)
            setor_atual = hierarquia['SETOR-ÓRGÃO']

        if itens_potenciais:
            salvar_decisao_anterior()
            decisao_atual = dict(hierarquia)

            nome_parts, texto_parts = [], []
            encontrou_texto = False
            for item in itens_potenciais:
                if not is_valid_decision_title(item, TIPOS_DE_DECISAO, TERMOS_EXCLUSAO):
                    encontrou_texto = True
                if encontrou_texto:
                    texto_parts.append(item)
                else:
                    nome_parts.append(item)

            decisao_atual['Nome_decisao'] = " ".join(nome_parts)
            decisao_atual['Texto'] = " ".join(texto_parts)

        cabecalho_buffer.clear()

    for span_tag in spans:
        attrs = parse_span_attributes(span_tag)
        texto = attrs['text']
        if not texto:
            continue

        tipo_elemento = get_element_type(attrs)

        if tipo_elemento == 'Órgão':
            processar_cabecalho_buffer()
            salvar_decisao_anterior()
            decisao_atual = {}
            orgao_atual = texto
            setor_atual = None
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
    colunas_finais = ['Órgão', 'SETOR-ÓRGÃO', 'Nome_decisao', 'Texto']
    for col in colunas_finais:
        if col not in df.columns:
            df[col] = None

    print(f"  ✅ {len(df)} decisões tabuladas do diário")
    return df[colunas_finais]
