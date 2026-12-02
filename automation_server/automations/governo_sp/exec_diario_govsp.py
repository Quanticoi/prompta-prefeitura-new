# -*- coding: utf-8 -*-
import os
import re
import sys
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime

import fitz  # PyMuPDF
import google.generativeai as genai
import markdown
import nltk
import pandas as pd
import pytz
import requests
import spacy
from tqdm import tqdm
import google.generativeai as genai

# Guardrails editoriais
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
from core.guardrails import aplicar_guardrails

# ==============================================================================
# BLOCO 0: CONFIGURAÇÕES GERAIS E INICIALIZAÇÃO
# ==============================================================================

print(f"--- Módulo de Análise do Diário Oficial de SP ---")
print(f"Iniciado em: {pd.Timestamp.now(tz='America/Sao_Paulo').strftime('%Y-%m-%d %H:%M:%S %Z')}")

# --- CONFIGURAÇÕES DO SCRIPT ---
PASTA_DOWNLOAD = "diarios_do_dia"
ARQUIVO_SAIDA_CSV = "diario_oficial_consolidado.csv"
MAX_WORKERS = 4
MAX_RETRIES = 3
TIMEZONE_SP = pytz.timezone('America/Sao_Paulo')
# O arquivo de regras agora é lido da raiz do repositório
# --- ALTERAÇÃO AQUI ---
# Constrói o caminho para o arquivo de regras de forma relativa ao script,
# garantindo que funcione de dentro da nova pasta.
SCRIPT_DIRECTORY = os.path.dirname(os.path.abspath(__file__))
NOME_ARQUIVO_REGRAS = os.path.join(SCRIPT_DIRECTORY, "regras_govsp.csv")

# Adicione este bloco para depuração
print("\n--- INICIANDO DEPURAÇÃO DE CATEGORIAS ---")
try:
    df_regras_debug = pd.read_csv(NOME_ARQUIVO_REGRAS, sep=';', encoding='latin1')
    df_regras_debug['Categoria'] = df_regras_debug['Categoria'].str.lower().str.strip()

    print("Categorias únicas encontradas no CSV (usando latin1):")
    categorias_encontradas = df_regras_debug['Categoria'].unique()
    print(categorias_encontradas)

    contem_mulher = df_regras_debug['Categoria'].str.contains("mulher", case=False, na=False).any()
    print(f"O script encontrou 'mulher' em alguma categoria? {contem_mulher}")

except Exception as e_debug:
    print(f"Erro durante a depuração: {e_debug}")
    print("--- FIM DA DEPURAÇÃO DE CATEGORIAS ---\n")

# --- URLs da API ---
BASE_URL_JOURNALS = "https://do-api-web-search.doe.sp.gov.br/v2/journals"
BASE_URL_SECTIONS = "https://do-api-web-search.doe.sp.gov.br/v2/sections"
BASE_URL_PDF_URL = "https://do-api-publication-pdf.doe.sp.gov.br/v1/editions/url"

# --- CONFIGURAÇÃO DE SEGREDOS (LIDOS DO AMBIENTE) ---
# No GitHub Actions, estes valores virão dos "Secrets" do repositório
GEMINI_API_KEY = os.getenv('GEMINI_API_KEY')
GMAIL_USER = os.getenv('GMAIL_USER')
GMAIL_APP_PASSWORD = os.getenv('GMAIL_APP_PASSWORD')
_recipients_1 = os.getenv('AUTOMATION_RECIPIENTS_1', '')
EMAIL_DESTINATARIOS = [e.strip() for e in _recipients_1.split(',') if e.strip()] if _recipients_1 else [
    "isabela.salgueiro@fsbcomunicacao.com.br",
    "paula.pereira@fsbcomunicacao.com.br",
    "vital.neto@fsbcomunicacao.com.br",
    "rui.lima@fsbholding.com.br",
    "karina.ferreira@fsbcomunicacao.com.br",
    "pedro.caramuru@setafsb.com.br"
]


# --- CONFIGURAÇÃO DA API DO GEMINI ---
print("--- Configurando API do Gemini ---")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

if not GEMINI_API_KEY:
    print("ERRO CRÍTICO: A variável de ambiente GEMINI_API_KEY não foi encontrada ou está vazia.")
    sys.exit("Encerrando: Chave de API ausente.")
else:
    print(f"API Key encontrada. Comprimento: {len(GEMINI_API_KEY)} caracteres.")
    try:
        genai.configure(api_key=GEMINI_API_KEY)
        print("API Key do Gemini configurada com sucesso na biblioteca.")
    except Exception as e_apikey:
        print(f"ERRO ao configurar API Key do Gemini: {e_apikey}")
        sys.exit("Encerrando: Falha na configuração da API.")

MODELO_GEMINI = 'gemini-2.5-flash'
print(f"Modelo Gemini definido como: {MODELO_GEMINI}")


print(f"--- Módulo de Filtragem de Pautas do Diário Oficial ---")
print(f"Iniciado em: {pd.Timestamp.now(tz='America/Sao_Paulo').strftime('%Y-%m-%d %H:%M:%S %Z')}")

session = requests.Session()
session.headers.update({
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36"
})

# ==============================================================================
# BLOCO 1: FUNÇÕES DE DOWNLOAD E PROCESSAMENTO DE PDF
# ==============================================================================
# (As funções de download e processamento de PDF permanecem as mesmas)

def sanitize_filename(name: str) -> str:
    return re.sub(r'[<>:"/\\|?*]', '_', name)

def download_pdf(download_url: str, file_path: str) -> str:
    for attempt in range(MAX_RETRIES):
        try:
            tamanho_ja_baixado = os.path.getsize(file_path) if os.path.exists(file_path) else 0
            headers = {'Range': f'bytes={tamanho_ja_baixado}-'} if tamanho_ja_baixado > 0 else {}
            response = session.get(download_url, headers=headers, stream=True, timeout=90)
            response.raise_for_status()
            modo_escrita = 'ab' if tamanho_ja_baixado > 0 and response.status_code == 206 else 'wb'
            with open(file_path, modo_escrita) as f:
                for chunk in response.iter_content(chunk_size=8192):
                    f.write(chunk)
            return f"Sucesso: {os.path.basename(file_path)}"
        except requests.exceptions.RequestException as e:
            print(f"   [Tentativa {attempt + 1}/{MAX_RETRIES}] Falha ao baixar {os.path.basename(file_path)}: {e}")
            time.sleep(2 ** attempt)
    if os.path.exists(file_path): os.remove(file_path)
    return f"Falha: {os.path.basename(file_path)}"

def processar_pdf_para_tabela(pdf_path: str) -> pd.DataFrame:
    try:
        doc = fitz.open(pdf_path)
        def int_to_rgb(c): r, g, b = (c >> 16) & 255, (c >> 8) & 255, c & 255; return f"rgb({r},{g},{b})"
        linhas_out = []
        for page_num in range(1, len(doc)):
            page = doc[page_num]
            spans = [s for b in page.get_text("dict")["blocks"] if "lines" in b for l in b["lines"] for s in l["spans"]]
            linhas_sep = [p['rect'] for p in page.get_drawings() if p['rect'].height<=1.5 and p['rect'].width>30]
            for i, s in enumerate(spans):
                fnt = s["font"]
                tag = (f'<span font="{s["font"]}" size="{s["size"]}" color="{int_to_rgb(s["color"])}" '
                       f'bold="{"Bold" in fnt or "SemiBo" in fnt}">{s["text"].strip()}</span>')
                linhas_out.append(tag)
                base, topo_prox = s['bbox'][3], spans[i+1]['bbox'][1] if i + 1 < len(spans) else page.rect.height
                for lin in linhas_sep:
                    if base < lin.y0 < topo_prox: linhas_out.append("<-- LINHA SEPARADORA -->"); break
        dou_text = "\n".join(linhas_out)
    except Exception as e: print(f"Erro ao ler PDF '{pdf_path}': {e}"); return pd.DataFrame()
    def parse_attrs(tag):
        if "<--" in tag: return {'type': 'LINHA_SEPARADORA'}
        attrs = {}
        attrs['font'] = (re.search(r'font="(.*?)"', tag) or [''])[0].replace('font="','').replace('"','')
        attrs['size'] = float((re.search(r'size="([\d\.]+)"', tag) or ['0'])[0].replace('size="','').replace('"',''))
        attrs['text'] = (re.search(r'>(.*?)</span>', tag, re.DOTALL) or [''])[0][1:-7].strip()
        attrs['type'] = 'TEXTO_FORMATADO'
        return attrs
    S_O, F_O = 14.0, 'FiraSansCondensed-Bold'
    S_S, F_S = 12.0, 'FiraSansCondensed-Bold'
    S_N, F_N = 10.0, 'FiraSansCondensed-SemiBo'
    TOL = 0.5
    def get_type(attrs):
        if attrs.get('type') == 'LINHA_SEPARADORA': return 'LINHA_SEPARADORA'
        sz, fnt = attrs.get('size', 0), attrs.get('font', '')
        if F_O in fnt and abs(sz-S_O)<=TOL: return 'ÓRGÃO'
        if F_S in fnt and abs(sz-S_S)<=TOL: return 'SETOR-ÓRGÃO'
        if F_N in fnt and abs(sz-S_N)<=TOL: return 'Nome_decisao'
        return 'Texto'
    def processar_dou(texto):
        linhas, dados = texto.strip().split('\n'), []
        org, setor, dec = None, None, None
        ult_tipo, sep_recente = None, False
        def salvar():
            nonlocal dec
            if dec:
                dados.append({"ÓRGÃO": org, "SETOR-ÓRGÃO": setor, "ÁREA-SETOR-ÓRGÃO": None,
                              "Nome_decisao": ' '.join(dec.get('Nome_decisao', '').split()),
                              "Texto": ' '.join(dec.get('Texto', '').split())})
            dec = None
        for lin in linhas:
            attrs = parse_attrs(lin)
            tipo = get_type(attrs)
            if tipo == 'LINHA_SEPARADORA': sep_recente=True; continue
            txt = attrs.get('text', '')
            if not txt or ("Volume" in txt and "Caderno Executivo" in txt): continue
            if tipo == 'ÓRGÃO':
                if ult_tipo == 'ÓRGÃO': org += " " + txt
                else: salvar(); org, setor = txt, None
            elif tipo == 'SETOR-ÓRGÃO':
                if ult_tipo == 'SETOR-ÓRGÃO' and not sep_recente: setor += " " + txt
                else: salvar(); setor = txt
            elif tipo == 'Nome_decisao':
                if ult_tipo == 'Nome_decisao' and dec: dec['Nome_decisao'] += " " + txt
                else: salvar(); dec = {"ÓRGÃO": org, "SETOR-ÓRGÃO": setor, "Nome_decisao": txt, "Texto": ""}
            elif 'Texto' in tipo and dec: dec["Texto"] += txt + " "
            ult_tipo, sep_recente = tipo, False
        salvar()
        return pd.DataFrame(dados)
    return processar_dou(dou_text)

def processar_e_concatenar_pdfs(lista_pdf_paths: list) -> pd.DataFrame:
    dfs = [processar_pdf_para_tabela(path) for path in tqdm(lista_pdf_paths, desc="Processando PDFs")]
    return pd.concat([df for df in dfs if not df.empty], ignore_index=True) if any(not df.empty for df in dfs) else pd.DataFrame()

# ==============================================================================
# BLOCO 2: FUNÇÕES DE NLP E ANÁLISE DE CONTEÚDO
# ==============================================================================

def remover_caracteres_de_controle(texto):
    return "".join(char for char in texto if unicodedata.category(char)[0] != 'C' or char in ['\n', '\r', '\t']) if isinstance(texto, str) else ""

def preprocessar_texto_para_filtro(texto_original, nlp_model, stopwords, usar_spacy):
    if not isinstance(texto_original, str): return []
    texto_limpo = re.sub(r'[^\w\s]', ' ', texto_original.lower())
    texto_limpo = re.sub(r'\s+', ' ', re.sub(r'\d+', ' ', texto_limpo)).strip()
    if usar_spacy and nlp_model:
        doc = nlp_model(texto_limpo)
        return [tok.lemma_.lower() for tok in doc if not tok.is_stop and tok.lemma_.lower() not in stopwords and len(tok.lemma_.strip()) > 2]
    else:
        tokens = nltk.word_tokenize(texto_limpo, language='portuguese')
        stemmer = nltk.stem.RSLPStemmer()
        return [stemmer.stem(tok) for tok in tokens if tok not in stopwords and len(tok.strip()) > 2]

def aplicar_filtro_e_pontuar(texto_original, nlp, stopwords, usar_spacy, regras):
    tokens = preprocessar_texto_para_filtro(texto_original, nlp, stopwords, usar_spacy)
    texto_str = " ".join(tokens)
    def _calc_score(df_regras):
        score = 0.0
        for _, r in df_regras.iterrows():
            termo, forca = str(r['Termo']), float(r['Forca'])
            if (' ' in termo and termo in texto_str) or (' ' not in termo and termo in tokens):
                score += forca
        return score
    if _calc_score(regras['descarte']) <= -10.0: return False, 0.0, 0.0, 0.0, 0.0
    p_cultura = _calc_score(regras['cultura'])
    p_parcerias = _calc_score(regras['parcerias'])
    p_mulher = _calc_score(regras['mulher'])
    p_sensiveis = _calc_score(regras['sensiveis'])
    passou = (p_cultura >= 1.0) or (p_parcerias >= 1.0) or (p_mulher >= 1.0) or (p_sensiveis >= 3.0)
    return passou, p_cultura, p_parcerias, p_mulher, p_sensiveis

# ==============================================================================
# BLOCO 3: ORQUESTRADOR PRINCIPAL
# ==============================================================================

def main():
    """Função principal que orquestra todo o fluxo."""
    os.makedirs(PASTA_DOWNLOAD, exist_ok=True)
    
    # --- FASE 1: DOWNLOAD E FILTRAGEM DE ARQUIVOS ---
    date_str_api = datetime.now(TIMEZONE_SP).strftime("%Y-%m-%d")  # Para API: 2025-12-18
    date_str = datetime.now(TIMEZONE_SP).strftime("%d/%m/%Y")  # Para exibição: 18/12/2025
    date_str_file = datetime.now(TIMEZONE_SP).strftime("%Y%m%d")  # Para nome de arquivo: 20251218
    print(f"--- INICIANDO PROCESSO PARA {date_str} ---")
    tasks = []
    try:
        journals = session.get(f"{BASE_URL_JOURNALS}?date={date_str_api}").json().get('items', [])
        print(f"📋 Encontrados {len(journals)} diários (journals)")
        for j in journals:
            sections = session.get(f"{BASE_URL_SECTIONS}?journalId={j['id']}&date={date_str_api}").json().get('items', [])
            print(f"   • {j['name']}: {len(sections)} seções")
            for s in sections:
                pdf_url_resp = session.get(f"{BASE_URL_PDF_URL}?JournalId={j['id']}&RootSectionId={s['id']}&EditionDate={date_str_api}").json()
                if pdf_url_resp.get('url'):
                    fname = f"{date_str_file}_{sanitize_filename(j['name'])}_{sanitize_filename(s['name'])}.pdf"
                    tasks.append((pdf_url_resp['url'], os.path.join(PASTA_DOWNLOAD, fname)))
                    print(f"      → PDF: {s['name']}")
                else:
                    print(f"      ✗ Sem URL: {s['name']}")
    except requests.exceptions.RequestException as e: print(f"Erro ao buscar diários: {e}")
    if not tasks: print("Nenhum diário encontrado."); return
    
    successful_paths = []
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = {executor.submit(download_pdf, url, path): path for url, path in tasks}
        for future in tqdm(as_completed(futures), total=len(tasks), desc="Baixando PDFs"):
            if "Sucesso" in future.result(): successful_paths.append(futures[future])
    if not successful_paths: print("Nenhum arquivo baixado."); return

    target_suffixes = ["_Executivo_Atos de Gestão e Despesas.pdf", "_Executivo_Atos de Pessoal.pdf",
                       "_Executivo_Atos Normativos.pdf", "_Legislativo_Atos Legislativos e Parlamentares da Assembleia.pdf"]
    paths_to_process = [p for p in successful_paths if os.path.basename(p) in {f"{date_str_file}{s}" for s in target_suffixes}]
    if not paths_to_process: print("Nenhum arquivo alvo encontrado para processamento."); return

    # --- FASE 2: PROCESSAMENTO DE PDF E CRIAÇÃO DO DATAFRAME ---
    print(f"\nProcessando {len(paths_to_process)} arquivos filtrados...")
    df_diario_completo = processar_e_concatenar_pdfs(sorted(paths_to_process))
    if df_diario_completo.empty: print("Nenhum dado extraído dos PDFs."); return
    df_diario_completo['Texto'] = df_diario_completo['Nome_decisao'] + " - " + df_diario_completo['Texto']
    df_diario_completo.to_csv(ARQUIVO_SAIDA_CSV, index=False)
    print(f"DataFrame intermediário salvo em '{ARQUIVO_SAIDA_CSV}'")

    # --- FASE 3: CONFIGURAÇÃO DE NLP E CARREGAMENTO DE REGRAS ---
    print("\n--- Configurando NLP e carregando regras de negócio ---")
    try:
        nltk.download('punkt', quiet=True); nltk.download('stopwords', quiet=True)
        nlp_spacy = spacy.load('pt_core_news_sm'); nlp_spacy.max_length = 1100000; usar_spacy = True
        print("Recursos NLTK e spaCy carregados.")
    except Exception as e: nlp_spacy=None; usar_spacy=False; print(f"ALERTA: spaCy não carregado ({e}). Usando NLTK Stemmer.")
    
    stopwords_pt = nltk.corpus.stopwords.words('portuguese')
    stopwords_pt.extend(['nº','sei','etc','art','lei','pg','doc','despacho','secretaria','gabinete','resolução','decreto'])

    regras = {}
    try:
        df_regras = pd.read_csv(NOME_ARQUIVO_REGRAS, sep=';', encoding='latin1')
        for col in ['Termo', 'Forca', 'Categoria']:
            if col not in df_regras.columns: raise ValueError(f"Coluna ausente: {col}")
        df_regras['Termo'] = df_regras['Termo'].str.lower().str.strip()
        df_regras['Forca'] = pd.to_numeric(df_regras['Forca'], errors='coerce')
        df_regras['Categoria'] = df_regras['Categoria'].str.lower().str.strip()
        df_regras.dropna(inplace=True)
        regras['cultura'] = df_regras[df_regras['Categoria'] == "secretaria da cultura, economia e indústria criativas"]
        regras['parcerias'] = df_regras[df_regras['Categoria'] == "secretaria de parcerias em investimentos"]
        regras['mulher'] = df_regras[df_regras['Categoria'] == "secretaria de políticas para a mulher"]
        regras['sensiveis'] = df_regras[df_regras['Categoria'] == "pontos sensiveis"]
        regras['descarte'] = df_regras[df_regras['Forca'] < 0]
        print("Regras de negócio carregadas e divididas com sucesso.")
    except Exception as e: print(f"ERRO CRÍTICO ao carregar regras de '{NOME_ARQUIVO_REGRAS}': {e}"); sys.exit()

    # --- FASE 4: FILTRAGEM INTELIGENTE E PREPARAÇÃO PARA IA ---
    print("\n--- Aplicando filtro inteligente nas publicações ---")
    df_obrigatorios = df_diario_completo[df_diario_completo['ÓRGÃO'].isin(["CASA CIVIL", "DECRETOS", "ATOS DO GOVERNADOR"])]
    df_para_filtrar = df_diario_completo[~df_diario_completo.index.isin(df_obrigatorios.index)]
    
    resultados = df_para_filtrar['Texto'].apply(lambda x: aplicar_filtro_e_pontuar(x, nlp_spacy, stopwords_pt, usar_spacy, regras))
    df_pontuacao = pd.DataFrame(resultados.tolist(), index=df_para_filtrar.index, columns=['passou','p_cultura','p_parcerias','p_mulher','p_sensiveis'])
    df_passaram = pd.concat([df_para_filtrar, df_pontuacao], axis=1).query('passou == True').copy()

    def definir_gatilho(row):
        if row['p_sensiveis'] >= 3.0: return "pontos sensiveis"
        if row['p_cultura'] >= 1.0: return "secretaria da cultura, economia e indústria criativas"
        if row['p_parcerias'] >= 1.0: return "secretaria de parcerias em investimentos"
        if row['p_mulher'] >= 1.0: return "secretaria de políticas para a mulher"
        return "Indefinida"
    if not df_passaram.empty: 
        df_passaram['categoria_gatilho'] = df_passaram.apply(definir_gatilho, axis=1)
    # --- SUBSTITUA O BLOCO ANTIGO POR ESTE NOVO BLOCO DE DEPURAÇÃO ---
    print("\n--- INICIANDO DEPURAÇÃO DE PONTUAÇÃO E GATILHO (FORMATO LEGÍVEL) ---")
    print(f"Total de pautas que passaram no filtro: {len(df_passaram)}")

    # Itera sobre cada pauta e imprime suas informações de forma clara
    for index, row in df_passaram.iterrows():
        print("-" * 60)
        print(f"PAUTA COM ÍNDICE: {index}")
        print(f"  > Pontuação Cultura:   {row['p_cultura']:.2f}")
        print(f"  > Pontuação Parcerias: {row['p_parcerias']:.2f}")
        print(f"  > Pontuação Mulher:    {row['p_mulher']:.2f}")
        print(f"  > Pontuação Sensíveis: {row['p_sensiveis']:.2f}")
        print(f"  > CATEGORIA FINAL:     {row['categoria_gatilho']}")
        print(f"  > Início do Texto:     {row['Texto'][:150]}...") # Mostra os primeiros 150 caracteres
            
        print("-" * 60)
    print("--- FIM DA DEPURAÇÃO DE PONTUAÇÃO E GATILHO ---\n")
        # --- FIM DO NOVO BLOCO DE DEPURAÇÃO ---
        

    df_final_gemini = pd.concat([df_obrigatorios.assign(tipo_selecao='Obrigatória'), df_passaram.assign(tipo_selecao='Pontuação')]).drop_duplicates(subset=['Texto'])
    if df_final_gemini.empty: print("Nenhuma publicação selecionada para análise da IA."); return

    # --- FASE 5: CHAMADA À API GEMINI E ENVIO DE E-MAIL ---
    print(f"\n--- {len(df_final_gemini)} pautas selecionadas. Preparando e enviando para o Gemini ---")
    
    # --- PROTEÇÃO CONTRA LIMITE DE TOKENS ---
    def estimar_tokens(texto):
        """Estimativa básica de tokens (aproximadamente 4 caracteres = 1 token)"""
        return len(texto) // 4

    def truncar_texto_se_necessario(texto, max_chars=8000):
        """Trunca texto se exceder limite de caracteres"""
        if len(texto) <= max_chars:
            return texto
        return texto[:max_chars] + "...\n[TEXTO TRUNCADO DEVIDO AO LIMITE]"

    def formatar_contexto(df, tipo_sel, cat=None):
        filtrado = df[df['tipo_selecao'] == tipo_sel]
        if cat: filtrado = filtrado[filtrado['categoria_gatilho'] == cat]
        textos = filtrado['Texto'].tolist()
        
        if not textos:
            return "Nenhuma pauta selecionada para esta categoria."
        
        # Limita número de pautas e trunca textos individuais
        textos_limitados = []
        for i, texto in enumerate(textos[:30]):  # Máximo 30 pautas por seção
            texto_truncado = truncar_texto_se_necessario(texto, 2000)  # 2000 chars por pauta
            textos_limitados.append(f"{i+1}: {texto_truncado}")
        
        resultado = "\n\n".join(textos_limitados)
        
        # Aplica limite final na seção completa
        resultado_final = truncar_texto_se_necessario(resultado, 15000)  # 15k chars por seção
        
        return remover_caracteres_de_controle(resultado_final)

    ctx = {
        'obrigatorio': formatar_contexto(df_final_gemini, 'Obrigatória'),
        'sensiveis': formatar_contexto(df_final_gemini, 'Pontuação', 'pontos sensiveis'),
        'cultura': formatar_contexto(df_final_gemini, 'Pontuação', 'secretaria da cultura, economia e indústria criativas'),
        'parcerias': formatar_contexto(df_final_gemini, 'Pontuação', 'secretaria de parcerias em investimentos'),
        'mulher': formatar_contexto(df_final_gemini, 'Pontuação', 'secretaria de políticas para a mulher'),
    }

    PROMPT = """
    Você é um jornalista e editor-chefe da Secretaria de Comunicação Social do governo federal. Sua missão é analisar as publicações do Diário Oficial da União para extrair pautas de comunicação de alto impacto.

    Sua análise deve ser dividida EXATAMENTE nas seções abaixo, sem adicionar ou remover nada:

    **1. INFORMATIVO INTERNO ESTRATÉGICO**
    - Baseado nos textos de "Análise Obrigatória".
    - Resuma as decisões mais importantes de forma direta e objetiva para o conhecimento interno da equipe.

    2. PONTOS SENSÍVEIS
 - Analise exclusivamente os textos fornecidos no bloco "TEXTOS DE PONTOS SENSÍVEIS".
 - Identifique atos com potencial de repercussão negativa na imprensa ou que sejam politicamente delicados e exijam preparação da comunicação. SEJA CRITERIOSO E SELETIVO. Monitore temas como aumento de impostos, cortes de orçamento, decisões judiciais adversas, etc.
  Dê atenção especial a atos que envolvem a exoneração e nomeação de delegados da polícia, atos que envolvam o centro da cidade São Paulo, decisões importantes da Secretaria de Educação, Secretaria da Mulher e Secretaria de Segurança Pública. Adicionalmente, procure ativamente por:
* Questionamentos do Legislativo: Fique atento a Requerimentos de Informação. O tema do requerimento (ex: questionamentos sobre a falta de obras, investigações de segurança, cancelamento de serviços) geralmente indica uma pauta negativa em desenvolvimento ou um ponto de atrito com parlamentares.
* Movimentações de Pessoal Estratégico: Além de delegados, monitore Processos Administrativos Disciplinares (PADs) e a nomeação ou exoneração de cargos de chefia em secretarias e autarquias estratégicas (como Fazenda, Planejamento, Casa Civil).
* Contratos e Finanças Públicas: Analise com cuidado atos de dispensa de licitação/chamamento público, grandes transferências de recursos e a abertura de créditos suplementares, pois podem ser questionados pela imprensa e órgãos de controle sobre sua finalidade e urgência.
* Impacto Direto no Cidadão: Atos de desapropriação, declaração de utilidade pública ou o cancelamento/alteração de serviços públicos (como linhas de transporte, programas sociais) são extremamente sensíveis por afetarem diretamente a vida das pessoas.
    Para cada pauta encontrada formate com:
    - Título de Alerta: Ex: **"Governo cancela serviço de transporte para o Zoológico."**
    - Fonte: **(Portaria, Decreto, Requerimento de Informação, etc.)**
    - Análise do Risco: Explique por que isso pode gerar uma crise de comunicação.

    **3. PAUTAS POSITIVAS | SECRETARIA DA CULTURA, ECONOMIA E INDÚSTRIA CRIATIVAS**
    - Analise **exclusivamente** os textos fornecidos no bloco "TEXTOS DA CULTURA".
    - Identifique pautas que mostrem ações positivas e concretas da gestão (criação de programas, investimentos, editais, nomeações relevantes, etc.).
    - Para cada pauta encontrada, formate como:
      - Título Jornalístico: **Secretaria prevê financiamento de 500 milhões a projeto inovador.**
      - Fonte: **(Portaria, Decreto, etc.)**
      - Explicação: **O que a decisão prevê e qual seu impacto positivo.**
    - Se não encontrar nada relevante, escreva: "Nenhuma pauta de destaque selecionada hoje."

    **4. PAUTAS POSITIVAS | SECRETARIA DE PARCERIAS EM INVESTIMENTOS**
    - Analise **exclusivamente** os textos fornecidos no bloco "TEXTOS DE PARCERIAS EM INVESTIMENTOS".
    - Identifique pautas que mostrem ações positivas e concretas (novas concessões, leilões, parcerias público-privadas, marcos regulatórios, etc.).
    - Para cada pauta encontrada, use o mesmo formato: Título Jornalístico, Fonte e Explicação.
    - Se não encontrar nada relevante, escreva: "Nenhuma pauta de destaque selecionada hoje."

    **5. PAUTAS POSITIVAS | SECRETARIA DE POLÍTICAS PARA A MULHER**
    - Analise **exclusivamente** os textos fornecidos no bloco "TEXTOS DE POLÍTICAS PARA A MULHER".
    - Identifique pautas que mostrem ações positivas e concretas (programas de proteção, campanhas, incentivos à liderança feminina, direitos, etc.).
    - Para cada pauta encontrada, use o mesmo formato: Título Jornalístico, Fonte e Explicação.
    - Se não encontrar nada relevante, escreva: "Nenhuma pauta de destaque selecionada hoje."

    Seja direto e entregue o conteúdo pronto para ser enviado. Coloque um "enter" (pule uma linha entre as categorias, entre o título, fonte e explicação, para o texto ficar mais fácil de ser lido).

    Esse e-mail vai ser enviado direto para equipe, através de uma integração automática. Portanto, não adicione saudações, despedidas ou qualquer outro texto fora do solicitado.  

    ---
    // INÍCIO DOS TEXTOS PARA ANÁLISE //

    --- TEXTOS DE ANÁLISE OBRIGATÓRIA (PARA SEÇÃO 1) ---
    {obrigatorio}

    --- TEXTOS DE PONTOS SENSÍVEIS (PARA SEÇÃO 2) ---
    {sensiveis}

    --- TEXTOS DA CULTURA (PARA SEÇÃO 2) ---
    {cultura}

    --- TEXTOS DE PARCERIAS EM INVESTIMENTOS (PARA SEÇÃO 3) ---
    {parcerias}

    --- TEXTOS DE POLÍTICAS PARA A MULHER (PARA SEÇÃO 4) ---
    {mulher}
    """
    
    # Verifica o tamanho total do prompt antes de enviar
    prompt_completo = PROMPT.format(**ctx)
    tokens_estimados = estimar_tokens(prompt_completo)
    
    print(f"Tamanho do prompt: {len(prompt_completo)} caracteres")
    print(f"Tokens estimados: {tokens_estimados:,}")
    
    # Limite conservador para evitar erro de tokens
    if tokens_estimados > 200000:
        print(f"⚠️  PROMPT MUITO GRANDE ({tokens_estimados:,} tokens). Reduzindo automaticamente...")
        
        # Reduz drasticamente o número de pautas por seção
        ctx = {
            'obrigatorio': formatar_contexto(df_final_gemini, 'Obrigatória'),
            'sensiveis': formatar_contexto(df_final_gemini[df_final_gemini['categoria_gatilho'] == 'pontos sensiveis'].head(10), 'Pontuação', 'pontos sensiveis'),
            'cultura': formatar_contexto(df_final_gemini[df_final_gemini['categoria_gatilho'] == 'secretaria da cultura, economia e indústria criativas'].head(8), 'Pontuação', 'secretaria da cultura, economia e indústria criativas'),
            'parcerias': formatar_contexto(df_final_gemini[df_final_gemini['categoria_gatilho'] == 'secretaria de parcerias em investimentos'].head(8), 'Pontuação', 'secretaria de parcerias em investimentos'),
            'mulher': formatar_contexto(df_final_gemini[df_final_gemini['categoria_gatilho'] == 'secretaria de políticas para a mulher'].head(8), 'Pontuação', 'secretaria de políticas para a mulher'),
        }
        
        prompt_completo = PROMPT.format(**ctx)
        tokens_estimados = estimar_tokens(prompt_completo)
        print(f"Tamanho reduzido: {len(prompt_completo)} caracteres ({tokens_estimados:,} tokens)")
        
        if tokens_estimados > 200000:
            print(f"❌ ERRO CRÍTICO: Mesmo após redução, o prompt ainda é muito grande ({tokens_estimados:,} tokens).")
            print("Email NÃO será enviado. Verifique manualmente o diário oficial.")
            return  # Para a função aqui

    try:
        modelo = genai.GenerativeModel(MODELO_GEMINI)
        print("Enviando prompt para o Gemini...")
        resposta = modelo.generate_content(prompt_completo)
        resposta_texto = aplicar_guardrails(resposta.text)
        print("Análise do Gemini recebida com sucesso.")
        
    except Exception as e:
        error_msg = str(e)
        if "token count exceeds" in error_msg:
            resposta_texto = f"""**ERRO: LIMITE DE TOKENS EXCEDIDO**

O diário oficial de hoje contém um volume muito grande de texto que excede o limite da API do Gemini.

**Detalhes do erro:**
- Tokens estimados: {tokens_estimados:,}
- Erro original: {error_msg}

**Ação necessária:**
É recomendado verificar manualmente o diário oficial de SP hoje para identificar pautas importantes.

Por favor, verifique manualmente o diário oficial em: https://www.imprensaoficial.com.br/"""
        else:
            resposta_texto = f"ERRO NA CHAMADA DA API DO GEMINI: {e}"
        
        print(f"❌ ERRO: {resposta_texto}")
        
        # IMPORTANTE: NÃO ENVIAR EMAIL EM CASO DE ERRO
        print("🚫 ERRO DETECTADO: Email NÃO será enviado devido ao erro na análise.")
        return  # Encerra a função sem enviar email

    # Verifica se a análise foi bem-sucedida antes de enviar email
    if "ERRO" in resposta_texto.upper():
        print("🚫 ERRO DETECTADO na resposta: Email NÃO será enviado.")
        return  # Encerra a função sem enviar email

    print("Entrega pelo painel de revisão. O executor legado não realiza disparos.")

if __name__ == "__main__":
    main()

