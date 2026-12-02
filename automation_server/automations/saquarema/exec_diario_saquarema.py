# -*- coding: utf-8 -*-
"""
===============================================================================
 EXTRATOR - Diário Oficial de Saquarema (D.O.S.)
 Site: https://dos.saquarema.rj.gov.br/
===============================================================================
 Script padronizado para extração e análise do Diário Oficial Eletrônico
 de Saquarema/RJ com integração Gemini AI e envio de e-mail.

 Fluxo:
   1. Acessa o site do D.O.S. e localiza o PDF do dia
   2. Baixa o PDF da edição
   3. Extrai texto do PDF (PyMuPDF/fitz)
   4. Estrutura decisões em DataFrame
   5. Aplica filtro NLP com regras CSV (Termo;Forca;Categoria)
   6. Envia contexto filtrado para Gemini AI
   7. Envia relatório por e-mail
===============================================================================
"""

# --- 1. IMPORTAÇÕES ---
import argparse
import math
import os
import re
import sys
import time
import traceback
import unicodedata
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from pathlib import Path
from typing import Optional, List, Dict, Tuple

import markdown
import nltk
import pandas as pd
import requests
import spacy
from bs4 import BeautifulSoup
from dotenv import load_dotenv

try:
    import fitz  # PyMuPDF
except ImportError:
    print("❌ PyMuPDF não instalado. Execute: pip install PyMuPDF")
    sys.exit(1)

try:
    from google import genai
except ImportError:
    print("❌ google-genai não instalado. Execute: pip install google-genai")
    sys.exit(1)

# Carrega variáveis de ambiente do arquivo .env (para execução local)
load_dotenv()

# Guardrails editoriais
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
from core.guardrails import aplicar_guardrails

# --- MODO TESTE (--teste): pula Gemini e envio de e-mail ---
_parser = argparse.ArgumentParser(add_help=False)
_parser.add_argument('--teste', action='store_true', default=False)
_args, _ = _parser.parse_known_args()
MODO_TESTE = _args.teste
if MODO_TESTE:
    print("\n⚠️  MODO TESTE ATIVADO — Gemini e e-mail serão ignorados.\n")

# ==============================================================================
# BLOCO 0: CONFIGURAÇÕES GERAIS E INICIALIZAÇÃO
# ==============================================================================

print(f"--- Módulo de Análise do Diário Oficial de Saquarema (D.O.S.) ---")
print(f"Iniciado em: {pd.Timestamp.now(tz='America/Sao_Paulo').strftime('%Y-%m-%d %H:%M:%S %Z')}")

# --- CONFIGURAÇÕES DO SCRIPT ---
BASE_URL = "https://dos.saquarema.rj.gov.br/"
PASTA_DESTINO = Path(os.path.dirname(os.path.abspath(__file__))) / "diarios"
PREFIXO_ARQUIVO = "dos"
SCRIPT_DIRECTORY = os.path.dirname(os.path.abspath(__file__))
NOME_ARQUIVO_REGRAS = os.path.join(SCRIPT_DIRECTORY, "regras_saquarema.csv")

# Modelo Gemini
MODELO_GEMINI = 'gemini-2.5-flash'

# --- CONFIGURAÇÃO DE SEGREDOS (LIDOS DO AMBIENTE) ---
GEMINI_API_KEY = os.getenv('GEMINI_API_KEY')
GMAIL_USER = os.getenv('GMAIL_USER')
GMAIL_APP_PASSWORD = os.getenv('GMAIL_APP_PASSWORD')
_recipients_1 = os.getenv('AUTOMATION_RECIPIENTS_1', '')
EMAIL_DESTINATARIOS = [e.strip() for e in _recipients_1.split(',') if e.strip()] if _recipients_1 else ["rui.lima@fsbholding.com.br", "vitor.bertini@fsb.com.br"]

# --- VERIFICAÇÃO DE SEGREDOS ---
if not MODO_TESTE and not all([GMAIL_USER, GMAIL_APP_PASSWORD, GEMINI_API_KEY]):
    print("ERRO CRÍTICO: Variáveis de ambiente/segredos não configuradas (GEMINI_API_KEY, GMAIL_USER, GMAIL_APP_PASSWORD).")
    sys.exit("Encerrando devido a segredos ausentes.")

# --- CONFIGURAÇÕES DE LIMITE DE TOKENS ---
MAX_INPUT_TOKENS = 1000000
TOKENS_PER_CHAR_ESTIMATE = 0.25
MAX_RETRY_ATTEMPTS = 5
BASE_RETRY_DELAY = 90
SERVER_OVERLOAD_DELAY = 180

# --- CONFIGURAÇÕES DE BUSCA DO DIÁRIO ---
# Horários de tentativa (America/Sao_Paulo): 10h, 14h, 17h
HORARIOS_TENTATIVA_BUSCA = [10, 14, 17]

# --- CONFIGURAÇÃO DA API DO GEMINI ---
client = None
if not MODO_TESTE:
    print("\n--- Configurando API do Gemini ---")
    try:
        client = genai.Client(api_key=GEMINI_API_KEY)
        print(f"API Key do Gemini configurada com sucesso.")
        print(f"Modelo a ser usado: {MODELO_GEMINI}")
    except Exception as e_apikey:
        print(f"ERRO ao configurar API Key do Gemini: {e_apikey}")
        sys.exit("Encerrando: Falha na configuração da API.")
else:
    print("--- Modo teste: API do Gemini não será configurada ---")

# Headers para simular navegador
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
}

# Mapeamento de meses em português para número
MESES_PT = {
    "janeiro": 1, "fevereiro": 2, "março": 3, "marco": 3,
    "abril": 4, "maio": 5, "junho": 6,
    "julho": 7, "agosto": 8, "setembro": 9,
    "outubro": 10, "novembro": 11, "dezembro": 12,
    "january": 1, "february": 2, "march": 3,
    "april": 4, "may": 5, "june": 6,
    "july": 7, "august": 8, "september": 9,
    "october": 10, "november": 11, "december": 12,
}


# ==============================================================================
# BLOCO 1: FUNÇÕES AUXILIARES
# ==============================================================================

def estimar_tokens(texto):
    """Estima o número de tokens baseado no número de caracteres."""
    return int(len(texto) * TOKENS_PER_CHAR_ESTIMATE)

def truncar_contexto_se_necessario(contexto, max_tokens):
    """Trunca o contexto se exceder o limite de tokens."""
    tokens_estimados = estimar_tokens(contexto)
    if tokens_estimados <= max_tokens:
        return contexto, tokens_estimados
    chars_para_manter = int((max_tokens * 0.9) / TOKENS_PER_CHAR_ESTIMATE)
    contexto_truncado = contexto[:chars_para_manter]
    aviso = "\n\n[AVISO: Contexto truncado devido ao limite de tokens da API]"
    contexto_final = contexto_truncado + aviso
    return contexto_final, estimar_tokens(contexto_final)

def remover_caracteres_de_controle(texto):
    """Remove caracteres de controle Unicode, mantendo quebras de linha."""
    if not isinstance(texto, str):
        return ""
    return "".join(
        char for char in texto
        if unicodedata.category(char)[0] != 'C' or char in ['\n', '\r', '\t']
    )


# ==============================================================================
# BLOCO 2: SCRAPING DO SITE DO D.O.S.
# ==============================================================================

def parse_data_publicacao(texto_data: str) -> Optional[datetime]:
    """Converte string de data do site para objeto datetime."""
    if not texto_data or not isinstance(texto_data, str):
        return None
    texto_data = texto_data.strip().lower()
    padrao = r"(\d{1,2})\s+de\s+(\w+)\s+de\s+(\d{4})"
    match = re.search(padrao, texto_data)
    if not match:
        return None
    dia = int(match.group(1))
    nome_mes = match.group(2).strip()
    ano = int(match.group(3))
    mes = MESES_PT.get(nome_mes)
    if mes is None:
        print(f"  ⚠️ Mês não reconhecido: '{nome_mes}'")
        return None
    try:
        return datetime(ano, mes, dia)
    except ValueError:
        return None


def buscar_edicoes_do_site(url: str = BASE_URL) -> List[Dict]:
    """Acessa o site do D.O.S. e extrai a lista de edições disponíveis."""
    print(f"\n{'='*60}")
    print(f"  ACESSANDO SITE: {url}")
    print(f"{'='*60}")

    try:
        response = requests.get(url, headers=HEADERS, timeout=30)
        response.raise_for_status()
        print(f"  ✅ Site acessado com sucesso (HTTP {response.status_code})")
    except requests.RequestException as e:
        print(f"  ❌ Erro ao acessar o site: {e}")
        return []

    soup = BeautifulSoup(response.text, "html.parser")
    edicoes = []

    # Estratégia 1: Buscar na tabela DataTable
    tabela = soup.find("table")
    if tabela:
        linhas = tabela.find_all("tr")
        for linha in linhas:
            colunas = linha.find_all("td")
            if len(colunas) >= 3:
                numero = colunas[0].get_text(strip=True)
                link_pdf = colunas[1].find("a")
                pdf_url = link_pdf.get("href") if link_pdf else None
                data_texto = colunas[2].get_text(strip=True)
                data_pub = parse_data_publicacao(data_texto)
                if pdf_url and data_pub:
                    edicoes.append({
                        "numero": numero,
                        "pdf_url": pdf_url,
                        "data_publicacao": data_pub,
                        "data_texto": data_texto,
                    })

    # Estratégia 2 (fallback): Buscar links diretos de PDF
    if not edicoes:
        print("  ⚠️ Tabela não encontrada, buscando links de PDF diretamente...")
        todos_links = soup.find_all("a", href=True)
        for link in todos_links:
            href = link.get("href", "")
            if "wp-content/uploads" in href and href.endswith(".pdf"):
                parent = link.find_parent()
                contexto = parent.get_text(strip=True) if parent else ""
                data_pub = parse_data_publicacao(contexto)
                nome_arquivo = href.split("/")[-1]
                match_num = re.search(r"D\.O\.S\._(\d+-\d+)", nome_arquivo)
                numero = match_num.group(1) if match_num else nome_arquivo
                edicoes.append({
                    "numero": numero,
                    "pdf_url": href,
                    "data_publicacao": data_pub,
                    "data_texto": contexto[:100] if contexto else "",
                })

    # Remover duplicatas por URL
    urls_vistas = set()
    edicoes_unicas = []
    for ed in edicoes:
        if ed["pdf_url"] not in urls_vistas:
            urls_vistas.add(ed["pdf_url"])
            edicoes_unicas.append(ed)

    print(f"  📋 {len(edicoes_unicas)} edições encontradas no site")
    return edicoes_unicas


def encontrar_edicao_por_data(
    edicoes: List[Dict],
    data_alvo: datetime,
    tolerancia_dias: int = 0,
) -> Optional[Dict]:
    """Encontra a edição mais recente publicada na data_alvo (com tolerância)."""
    melhor = None
    menor_diff = None
    for ed in edicoes:
        if ed["data_publicacao"] is None:
            continue
        diff = (data_alvo - ed["data_publicacao"]).days
        if 0 <= diff <= tolerancia_dias:
            if menor_diff is None or diff < menor_diff:
                menor_diff = diff
                melhor = ed
    return melhor


# ==============================================================================
# BLOCO 3: DOWNLOAD E EXTRAÇÃO DO PDF
# ==============================================================================

def baixar_pdf(pdf_url: str, caminho_destino: Path) -> bool:
    """Baixa o PDF da URL fornecida e salva no caminho de destino."""
    print(f"\n  📥 Baixando PDF...")
    print(f"     URL: {pdf_url}")
    print(f"     Destino: {caminho_destino}")
    try:
        response = requests.get(pdf_url, headers=HEADERS, timeout=120, stream=True)
        response.raise_for_status()
        caminho_destino.parent.mkdir(parents=True, exist_ok=True)
        with open(caminho_destino, "wb") as f:
            for chunk in response.iter_content(chunk_size=8192):
                f.write(chunk)
        tamanho = caminho_destino.stat().st_size
        print(f"  ✅ PDF salvo! Tamanho: {tamanho / (1024 * 1024):.2f} MB")
        if tamanho < 1024:
            print(f"  ⚠️ Arquivo muito pequeno ({tamanho} bytes). Pode estar corrompido.")
            return False
        return True
    except requests.RequestException as e:
        print(f"  ❌ Erro ao baixar PDF: {e}")
        return False


def extrair_texto_pdf(pdf_path: Path) -> str:
    """Extrai texto formatado de todas as páginas do PDF usando PyMuPDF."""
    print(f"\n  📄 Extraindo texto do PDF: {pdf_path.name}")
    try:
        documento = fitz.open(str(pdf_path))
        total_paginas = documento.page_count
        print(f"     Total de páginas: {total_paginas}")

        def int_to_rgb(c):
            r, g, b = (c >> 16) & 255, (c >> 8) & 255, c & 255
            return f"rgb({r},{g},{b})"

        text_lines = []
        for page in documento:
            blocks = page.get_text("dict")["blocks"]
            for b in blocks:
                if "lines" in b:
                    for l in b["lines"]:
                        for s in l["spans"]:
                            fnt = s["font"]
                            tag = (
                                f'<span font="{s["font"]}" size="{s["size"]}" '
                                f'color="{int_to_rgb(s["color"])}" '
                                f'bold="{"Bold" in fnt}">{s["text"]}</span>'
                            )
                            text_lines.append(tag)

        documento.close()
        texto_completo = "\n".join(text_lines)
        print(f"  ✅ Texto extraído de {total_paginas} páginas")
        return texto_completo
    except Exception as e:
        print(f"  ❌ Erro ao extrair texto do PDF: {e}")
        traceback.print_exc()
        return ""


# ==============================================================================
# BLOCO 4: TABULAÇÃO/ESTRUTURAÇÃO DAS DECISÕES
# ==============================================================================

# Padrões para tipos de ato administrativo



from parser_atos import tabular_dados_saquarema


# ==============================================================================
# BLOCO 5: NLP E FILTRAGEM COM REGRAS CSV
# ==============================================================================

def preprocessar_texto_para_filtro(texto_original, nlp_model, stopwords, usar_spacy):
    """Pré-processa texto usando spaCy (lemas) ou NLTK (stems)."""
    if not isinstance(texto_original, str):
        return []
    texto_limpo = re.sub(r'[^\w\s]', ' ', texto_original.lower())
    texto_limpo = re.sub(r'\s+', ' ', re.sub(r'\d+', ' ', texto_limpo)).strip()
    if usar_spacy and nlp_model:
        doc = nlp_model(texto_limpo)
        return [
            tok.lemma_.lower() for tok in doc
            if not tok.is_stop and tok.lemma_.lower() not in stopwords and len(tok.lemma_.strip()) > 2
        ]
    else:
        tokens = nltk.word_tokenize(texto_limpo, language='portuguese')
        stemmer = nltk.stem.RSLPStemmer()
        return [
            stemmer.stem(tok) for tok in tokens
            if tok not in stopwords and len(tok.strip()) > 2
        ]


def aplicar_filtro_e_pontuar(texto_original, nlp, stopwords, usar_spacy, df_regras_propositivas, df_regras_crise, df_regras_descarte):
    """
    Aplica filtro de pontuação baseado nas regras CSV.
    Retorna: (passou, score_propositiva, score_crise)
    """
    tokens = preprocessar_texto_para_filtro(texto_original, nlp, stopwords, usar_spacy)
    texto_str = " ".join(tokens)

    def _calc_score(df_regras):
        score = 0.0
        for _, r in df_regras.iterrows():
            termo = str(r['Termo'])
            forca = float(r['Forca'])
            if (' ' in termo and termo in texto_str) or (' ' not in termo and termo in tokens):
                score += forca
        return score

    # Primeiro verifica descarte
    if _calc_score(df_regras_descarte) <= -10.0:
        return False, 0.0, 0.0

    p_propositiva = _calc_score(df_regras_propositivas)
    p_crise = _calc_score(df_regras_crise)

    passou = (p_propositiva >= 20.0) or (p_crise >= 15.0)
    return passou, p_propositiva, p_crise


# ==============================================================================
# BLOCO 6: ANÁLISE COM IA E ENVIO DE E-MAIL
# ==============================================================================

def analisar_e_enviar_email(df_diario_completo, data_boletim):
    """Aplica regras de negócio, chama Gemini e envia e-mail com relatório."""
    if df_diario_completo.empty:
        print("  ⚠️ DataFrame vazio, não há o que analisar. Encerrando sem enviar mensagem.")
        return

    # --- 1. CONFIGURAÇÃO NLP ---
    print("\n--- Configurando NLP e carregando regras de negócio ---")
    try:
        nltk.download('punkt', quiet=True)
        nltk.download('punkt_tab', quiet=True)
        nltk.download('stopwords', quiet=True)
        nltk.download('rslp', quiet=True)
        nlp_spacy = spacy.load('pt_core_news_sm')
        nlp_spacy.max_length = 1100000
        usar_spacy = True
        print("Recursos NLTK e spaCy carregados.")
    except Exception as e:
        nlp_spacy = None
        usar_spacy = False
        print(f"ALERTA: spaCy não carregado ({e}). Usando NLTK Stemmer.")

    stopwords_pt = nltk.corpus.stopwords.words('portuguese')
    stopwords_pt.extend([
        'nº', 'sei', 'etc', 'art', 'lei', 'pg', 'doc',
        'despacho', 'secretaria', 'gabinete', 'resolução', 'decreto',
        'municipal', 'prefeitura', 'saquarema'
    ])

    # --- 2. CARREGAMENTO DE REGRAS ---
    try:
        df_regras = pd.read_csv(NOME_ARQUIVO_REGRAS, sep=';', encoding='latin1')
        for col in ['Termo', 'Forca', 'Categoria']:
            if col not in df_regras.columns:
                raise ValueError(f"Coluna ausente: {col}")
        df_regras['Termo'] = df_regras['Termo'].astype(str).str.lower().str.strip()
        df_regras['Forca'] = pd.to_numeric(df_regras['Forca'], errors='coerce')
        df_regras['Categoria'] = df_regras['Categoria'].astype(str).str.lower().str.strip()
        df_regras.dropna(subset=['Termo', 'Forca', 'Categoria'], inplace=True)

        df_regras_propositivas = df_regras[df_regras['Categoria'] == 'propositiva'].copy()
        df_regras_crise = df_regras[df_regras['Categoria'] == 'crise'].copy()
        df_regras_descarte = df_regras[df_regras['Forca'] < 0].copy()

        print(f"{len(df_regras_propositivas)} regras 'propositiva' carregadas.")
        print(f"{len(df_regras_crise)} regras 'crise' carregadas.")
        print(f"{len(df_regras_descarte)} regras 'descarte' carregadas.")
    except Exception as e:
        print(f"ERRO CRÍTICO ao carregar regras de '{NOME_ARQUIVO_REGRAS}': {e}")
        return

    # --- 3. CONCATENAR TEXTO COMPLETO ---
    df_diario_completo['Texto_Completo'] = (
        df_diario_completo['Nome_decisao'].fillna('') + " " +
        df_diario_completo['Texto'].fillna('')
    )

    # --- 4. SEPARAR OBRIGATÓRIOS ---
    ORGAOS_OBRIGATORIOS = [
        "ATOS DO PODER EXECUTIVO",
        "GABINETE DO PREFEITO",
        "GABINETE DA PREFEITA",
        "PROCURADORIA GERAL",
    ]

    df_obrigatorios = pd.DataFrame()
    df_para_filtrar = df_diario_completo.copy()

    if 'Órgão' in df_diario_completo.columns:
        # Normaliza para comparação
        df_diario_completo['_orgao_upper'] = df_diario_completo['Órgão'].fillna('').str.upper().str.strip()
        filtro = df_diario_completo['_orgao_upper'].isin(ORGAOS_OBRIGATORIOS)
        df_obrigatorios = df_diario_completo[filtro].copy()
        df_para_filtrar = df_diario_completo[~filtro].copy()
        df_diario_completo.drop(columns=['_orgao_upper'], inplace=True)
        print(f"{len(df_obrigatorios)} publicações de órgãos obrigatórios separadas.")

    # --- 5. APLICAR FILTRO ---
    print(f"\n--- Aplicando filtro inteligente em {len(df_para_filtrar)} publicações ---")
    resultados = df_para_filtrar['Texto_Completo'].apply(
        lambda x: aplicar_filtro_e_pontuar(
            x, nlp_spacy, stopwords_pt, usar_spacy,
            df_regras_propositivas, df_regras_crise, df_regras_descarte
        )
    )
    df_pontuacao = pd.DataFrame(
        resultados.tolist(),
        index=df_para_filtrar.index,
        columns=['passou', 'p_propositiva', 'p_crise']
    )
    df_passaram = pd.concat([df_para_filtrar, df_pontuacao], axis=1).query('passou == True').copy()
    print(f"{len(df_passaram)} publicações passaram no filtro de pontuação.")

    # --- 6. PREPARAR PARA GEMINI ---
    df_obrigatorios['tipo_selecao'] = 'Obrigatória'
    df_passaram['tipo_selecao'] = 'Pontuação'

    df_final_gemini = pd.concat(
        [df_obrigatorios, df_passaram], ignore_index=True
    ).drop_duplicates(subset=['Texto_Completo'])

    if df_final_gemini.empty:
        print("Nenhuma publicação selecionada para análise da IA.")
        return

    print(f"\n--- {len(df_final_gemini)} pautas selecionadas. Preparando para o Gemini ---")

    # Preparação do contexto
    textos_obrigatorios = df_final_gemini[
        df_final_gemini['tipo_selecao'] == 'Obrigatória'
    ]['Texto_Completo'].tolist()

    textos_filtrados = df_final_gemini[
        df_final_gemini['tipo_selecao'] == 'Pontuação'
    ]['Texto_Completo'].tolist()

    partes_contexto = []
    if textos_obrigatorios:
        partes_contexto.append("--- Textos de Órgãos de Análise Obrigatória ---")
        partes_contexto.extend(textos_obrigatorios)
    if textos_filtrados:
        partes_contexto.append("\n--- Outras Decisões (Selecionadas pelo Filtro de Relevância) ---")
        partes_contexto.extend(textos_filtrados)

    contexto_para_api = unicodedata.normalize(
        'NFKD', "\n\n".join(partes_contexto)
    ).encode('ascii', 'ignore').decode('utf-8')

    contexto_limitado, tokens_estimados = truncar_contexto_se_necessario(
        contexto_para_api, MAX_INPUT_TOKENS
    )
    print(f"📊 Tokens estimados no contexto: {tokens_estimados:,}")

    # --- 7. PROMPT PARA GEMINI ---
    PROMPT_FINAL = """
    Você é um assessor de imprensa sênior da Prefeitura de Saquarema/RJ especializado em BLINDAGEM REPUTACIONAL E COMUNICAÇÃO INSTITUCIONAL. Sua missão é identificar no Diário Oficial assuntos de ALTO IMPACTO com potencial de repercussão (negativa ou positiva) para a imagem da gestão.

    Contexto de Negócio (DNA do Monitoramento):
    - Foco em Comunicação Institucional e Blindagem Reputacional
    - Prioridade: decisões que impactam a percepção pública sobre probidade da gestão
    - Objetivo: dar tempo de resposta à assessoria antes que crises irrompam

    Sua resposta DEVE ser o relatório em si. Comece DIRETAMENTE com a primeira seção. NÃO inclua saudações ou preâmbulos. A própria resposta será enviada por e-mail.

    --- ESTRUTURA DA RESPOSTA ---

    ## RESUMO EXECUTIVO
    (2-3 parágrafos com panorama geral do diário, principais decisões do Poder Executivo e tendências observadas)

    ## PROGRAMAS SOCIAIS E EDUCACIONAIS
    **Foco:** Conexão Universitária, Escola Viva, bolsas, transferência de renda, repasses, auditorias
    
    Liste QUALQUER decisão relacionada. Se houver investigação, suspensão ou irregularidade (TCE-RJ, MPRJ): destaque com risco. Se não houver, omita.

    ## EVENTOS E CONTRATAÇÕES CULTURAIS
    **Foco:** Saquarema Country, Réveillon, Natal de Luz, Festival de Verão, WSL, Carnaval, shows
    
    Liste licitações, inexigibilidades, contratos. Dê destaque a valores elevados e justificativas de dispensa. Se não houver, omita.

    ## GATILHOS DE CRISE (SINAIS DE ALERTA)
    **Foco:** MPRJ, TCE-RJ, STF, inquéritos, recomendações, CPI, afastamentos, interdições, improbidade
    
    **ATENÇÃO MÁXIMA.** Liste com exactidão: Órgão de origem, tipo de ação (inquérito/recomendação/suspensão), assunto afetado. Nível de risco. Se não houver, omita.

    ## OPORTUNIDADES DE COMUNICAÇÃO (AGENDA POSITIVA)
    **Foco:** Asfaltamento, inaugurações, escolas, creches, postos de saúde, concursos públicos, convênios
    
    Liste pautas com potencial de impacto positivo em comunicação. Se não houver, omita.

    ## MOVIMENTAÇÃO POLÍTICA (RH DE CONFIANÇA)
    **Foco:** Nomeações e exonerações de secretários e assessores de alto escalão
    
    Prioritários: Lucimar Vidal, Manoela Ramos, Antonio Peres Alves, Rafael Castro, João Alberto Oliveira, Patricia Oliveira, Joice Bravo, Marcia Azeredo, Evanildo Santos. Se não houver, omita.

    ---

    CRITÉRIOS DE SELEÇÃO:

    INCLUA: Licitações/édital > R$500k | Programas sociais e infraestrutura | Controle externo (MPRJ/TCE-RJ/STF) | Nomeações de secretários | Eventos municipais

    EXCLUA: Férias, licenças, aposentadorias | Tributação rotineira (IPTU/ITBI) | Exames admissionais | Homenagens e eventos internos | Manutenção predial

    FORMATAÇÃO: Use Markdown (## títulos, **negrito**, * listas). Seja direto. Omita blocos vazios.

    --- TEXTOS DO DIÁRIO OFICIAL DE SAQUAREMA PARA ANÁLISE ---

    {contexto_combinado}
    """

    prompt_para_api = PROMPT_FINAL.format(contexto_combinado=contexto_limitado)

    # --- 8. CHAMADA DA API COM RETRY ---
    print("⏸️  Aguardando 60 segundos para evitar conflitos de quota...")
    time.sleep(60)

    resposta_texto = None
    gemini_sucesso = False

    for tentativa in range(MAX_RETRY_ATTEMPTS):
        try:
            print(f"🤖 Tentativa {tentativa + 1}/{MAX_RETRY_ATTEMPTS} - Chamando Gemini ({MODELO_GEMINI})...")
            resposta = client.models.generate_content(
                model=MODELO_GEMINI,
                contents=prompt_para_api
            )
            resposta_texto = aplicar_guardrails(resposta.text)
            print(f"✅ Análise da IA concluída com sucesso")
            gemini_sucesso = True
            break
        except Exception as e:
            erro_str = str(e)
            print(f"❌ Erro na tentativa {tentativa + 1}: {erro_str[:100]}...")

            if tentativa >= MAX_RETRY_ATTEMPTS - 1:
                print("❌ Todas as tentativas falharam. Encerrando sem enviar e-mail.")
                break

            if "503" in erro_str or "overloaded" in erro_str.lower():
                delay = SERVER_OVERLOAD_DELAY
            elif "429" in erro_str or "quota" in erro_str.lower() or "rate" in erro_str.lower():
                delay = BASE_RETRY_DELAY * (2 ** tentativa)
                retry_match = re.search(r'retry in ([0-9.]+)s', erro_str)
                if retry_match:
                    delay = max(delay, math.ceil(float(retry_match.group(1))))
            else:
                delay = BASE_RETRY_DELAY * (tentativa + 1)

            print(f"⏱️  Aguardando {delay} segundos antes da próxima tentativa...")
            time.sleep(delay)

    # --- 9. ENVIO DE E-MAIL ---
    if gemini_sucesso and resposta_texto and resposta_texto.strip():
        if (resposta_texto.upper().startswith("ERRO:") or
                "ERRO CRÍTICO" in resposta_texto.upper()):
            print("  ⚠️ Detectado erro na resposta do Gemini. Email NÃO será enviado.")
            return

        # Formata a data do boletim
        print("Entrega pelo painel de revisão. O executor legado não realiza disparos.")
    else:
        print("\n  ⚠️ Email NÃO foi enviado - análise do Gemini falhou ou está vazia.")
        print("  ℹ️  Encerrando sem enviar mensagem (falha no processamento com IA).")


# ==============================================================================
# BLOCO 7: ORQUESTRADOR PRINCIPAL
# ==============================================================================

def main():
    """Função principal que orquestra todo o fluxo."""
    print("\n" + "=" * 60)
    print("  🏛️  DIÁRIO OFICIAL DE SAQUAREMA (D.O.S.) - ANÁLISE AUTOMATIZADA")
    print("=" * 60)

    agora_sp = datetime.now(tz=ZoneInfo("America/Sao_Paulo"))
    data_hoje = agora_sp.date()
    data_alvo = agora_sp.replace(tzinfo=None)  # naive para compatibilidade com parse_data_publicacao
    print(f"  📅 Data alvo (America/Sao_Paulo): {data_hoje.strftime('%d/%m/%Y')}")
    print(f"  📂 Pasta destino: {PASTA_DESTINO}")
    print(f"  🔒 TRAVA ATIVA: apenas o diário publicado em {data_hoje.strftime('%d/%m/%Y')} será processado")

    # --- FASE 1: Buscar edição do dia com retry nos horários agendados ---
    edicao = None
    total_tentativas = len(HORARIOS_TENTATIVA_BUSCA)
    for tentativa, hora_alvo in enumerate(HORARIOS_TENTATIVA_BUSCA):
        # Aguardar até o horário programado (se ainda não passou)
        agora_sp_check = datetime.now(tz=ZoneInfo("America/Sao_Paulo"))
        horario_alvo = agora_sp_check.replace(hour=hora_alvo, minute=0, second=0, microsecond=0)
        if agora_sp_check < horario_alvo:
            espera = (horario_alvo - agora_sp_check).total_seconds()
            print(f"\n  ⏱️  Aguardando até {hora_alvo}:00 para tentar buscar o diário ({int(espera)}s)...")
            time.sleep(espera)

        print(f"\n{'='*60}")
        print(f"  🔍 Tentativa {tentativa + 1}/{total_tentativas} (horário {hora_alvo}:00) - Buscando diário do dia")
        print(f"{'='*60}")
        
        edicoes = buscar_edicoes_do_site()
        if not edicoes:
            print("\n  ⚠️ Não foi possível obter a lista de edições do site.")
            if tentativa < total_tentativas - 1:
                print(f"  ℹ️  Próxima tentativa às {HORARIOS_TENTATIVA_BUSCA[tentativa + 1]}:00.")
                continue
            else:
                print("  ❌ Todas as tentativas falharam.")
                sys.exit("ERRO: Diário do dia não encontrado após todas as tentativas agendadas (10h, 14h, 17h).")

        print(f"\n  📋 Edições disponíveis no site:")
        for ed in edicoes[:10]:
            data_str = (
                ed["data_publicacao"].strftime("%d/%m/%Y")
                if ed["data_publicacao"]
                else "data desconhecida"
            )
            print(f"     • Edição {ed['numero']} - {data_str}")

        # Buscar EXCLUSIVAMENTE o diário do dia (tolerância = 0)
        edicao = encontrar_edicao_por_data(edicoes, data_alvo, tolerancia_dias=0)
        
        if edicao is not None:
            data_diario = edicao["data_publicacao"].date()
            print(f"\n  🔎 Verificando data: diário={data_diario.strftime('%d/%m/%Y')} | hoje={data_hoje.strftime('%d/%m/%Y')}")
            if data_diario != data_hoje:
                print(f"  🚫 BLOQUEADO: diário da edição {edicao['numero']} é de {data_diario.strftime('%d/%m/%Y')}, mas hoje é {data_hoje.strftime('%d/%m/%Y')}.")
                print("  ℹ️  Encerrando sem processar (somente o diário do dia atual é aceito).")
                return
            print(f"  ✅ Diário do dia encontrado: Edição {edicao['numero']}")
            print(f"     Publicada em: {data_diario.strftime('%d/%m/%Y')} ✔")
            break
        else:
            print(f"\n  ⚠️ Diário de {data_alvo.strftime('%d/%m/%Y')} ainda não disponível.")
            if tentativa < total_tentativas - 1:
                print(f"  ℹ️  Próxima tentativa às {HORARIOS_TENTATIVA_BUSCA[tentativa + 1]}:00.")
            else:
                print("  ❌ Diário do dia não encontrado após todas as tentativas agendadas (10h, 14h, 17h).")
                sys.exit("ERRO: Diário do dia não encontrado. Nenhum e-mail será enviado.")
    
    if edicao is None:
        sys.exit("ERRO: Não foi possível localizar o diário do dia.")

    # --- FASE 3: Baixar PDF ---
    print(f"\n{'='*60}")
    print(f"  📥 FASE: Download do PDF")
    print(f"{'='*60}")
    
    data_para_nome = edicao["data_publicacao"] or data_alvo
    nome_arquivo = f"{PREFIXO_ARQUIVO}_{data_para_nome.strftime('%d-%m')}.pdf"
    caminho_pdf = PASTA_DESTINO / nome_arquivo

    if caminho_pdf.exists():
        print(f"\n  📁 PDF já existe: {caminho_pdf}. Pulando download.")
    else:
        sucesso = baixar_pdf(edicao["pdf_url"], caminho_pdf)
        if not sucesso:
            print("\n  ❌ Falha no download do PDF. Encerrando sem enviar mensagem.")
            return

    # --- FASE 4: Extrair texto do PDF ---
    print(f"\n{'='*60}")
    print(f"  📄 FASE: Extração de texto do PDF")
    print(f"{'='*60}")
    
    texto_extraido = extrair_texto_pdf(caminho_pdf)
    if not texto_extraido:
        print("\n  ❌ Não foi possível extrair texto do PDF. Encerrando sem enviar mensagem.")
        return

    # --- FASE 5: Tabular decisões ---
    print(f"\n{'='*60}")
    print(f"  📊 FASE: Tabulação de decisões")
    print(f"{'='*60}")
    
    df_diario = tabular_dados_saquarema(texto_extraido)

    if df_diario.empty:
        print("\n  ⚠️ Nenhuma decisão tabulada. Tentando fallback com texto bruto...")
        # Fallback: criar DataFrame com texto bruto por blocos
        texto_bruto = BeautifulSoup(f"<div>{texto_extraido}</div>", 'html.parser').get_text(separator='\n')
        blocos = [b.strip() for b in texto_bruto.split('\n\n') if len(b.strip()) > 50]
        if blocos:
            df_diario = pd.DataFrame({
                'Órgão': ['GERAL'] * len(blocos),
                'SETOR-ÓRGÃO': [None] * len(blocos),
                'Nome_decisao': [b[:100] for b in blocos],
                'Texto': blocos,
            })
            print(f"  ✅ Fallback: {len(df_diario)} blocos de texto recuperados.")
        else:
            print("  ❌ Nenhum conteúdo recuperável. Encerrando sem enviar mensagem.")
            return

    print(f"  ✅ Tabulação concluída: {len(df_diario)} registros encontrados")

    # --- FASE 6: Análise IA + E-mail ---
    if MODO_TESTE:
        print(f"\n{'='*60}")
        print("  ⚠️  MODO TESTE: pulando Gemini e e-mail")
        print(f"{'='*60}")
        print(f"\n📊 Resumo do DataFrame filtrado:")
        print(f"   Registros totais: {len(df_diario)}")
        print(f"   Colunas: {list(df_diario.columns)}")
        if 'Órgão' in df_diario.columns:
            print(f"   Órgãos encontrados: {df_diario['Órgão'].nunique()}")
            for orgao in df_diario['Órgão'].unique()[:15]:
                n = len(df_diario[df_diario['Órgão'] == orgao])
                print(f"      • {orgao}: {n} registro(s)")
        print(f"\n📝 Amostra dos primeiros registros:")
        print(df_diario.head(10).to_string(max_colwidth=80))
    else:
        print(f"\n{'='*60}")
        print(f"  🤖 FASE: Análise com IA e envio de e-mail")
        print(f"{'='*60}")
        # Passa a data da edição para incluir no boletim
        data_boletim = edicao["data_publicacao"] or data_alvo
        analisar_e_enviar_email(df_diario, data_boletim)

    print(f"\n{'='*60}")
    print(f"  ✅ PROCESSO CONCLUÍDO")
    print(f"{'='*60}\n")


if __name__ == "__main__":
    main()
