# --- 1. IMPORTAÇÕES ---
import requests
import pandas as pd
import xml.etree.ElementTree as ET
import zipfile
import io
from datetime import date, timedelta
from datetime import date
from bs4 import BeautifulSoup
from zoneinfo import ZoneInfo
import pandas as pd
import re
import math
import nltk
import spacy
import sys
import os
import time
from datetime import datetime
import markdown
import unicodedata

# Guardrails editoriais
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
from core.guardrails import aplicar_guardrails

# --- 2. CONFIGURAÇÃO E CREDENCIAIS ---
login = "gabriel.croquer@fsbcomunicacao.com.br"
senha = "gazuco24"
data_busca = date.today()
data_formatada = data_busca.strftime("%Y-%m-%d")
secoes_para_buscar = ["DO1"]
url_login = "https://inlabs.in.gov.br/logar.php"
url_download_base = "https://inlabs.in.gov.br/index.php?p="

# Inicializar variável de controle de envio de email (SEGURANÇA)
gemini_sucesso = False
resposta_gemini_texto = None

# --- 3. EXECUÇÃO: LOGIN, DOWNLOAD E PROCESSAMENTO CORRETO ---
s = requests.Session()
df_dou_final = pd.DataFrame()
todos_os_atos = []

try:
    print("Tentando fazer login...")
    payload = {"email": login, "password": senha}
    headers = {
        "Content-Type": "application/x-www-form-urlencoded",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
        "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
        "Accept-Encoding": "gzip, deflate, br",
        "Connection": "keep-alive",
        "Upgrade-Insecure-Requests": "1"
    }

    # Configurar timeout personalizado
    timeout = 30  # 30 segundos
    print(f"🔗 Conectando ao servidor inlabs.in.gov.br (timeout: {timeout}s)...")
    
    # Tentativas com retry
    max_tentativas = 3
    for tentativa in range(max_tentativas):
        try:
            response_login = s.post(url_login, data=payload, headers=headers, timeout=timeout)
            response_login.raise_for_status()
            break
        except requests.exceptions.ConnectTimeout:
            print(f"⏰ Timeout na tentativa {tentativa + 1}/{max_tentativas}")
            if tentativa < max_tentativas - 1:
                import time
                wait_time = (tentativa + 1) * 10  # 10s, 20s, 30s
                print(f"⏸️ Aguardando {wait_time}s antes da próxima tentativa...")
                time.sleep(wait_time)
            else:
                raise
        except requests.exceptions.ConnectionError as e:
            print(f"🌐 Erro de conexão na tentativa {tentativa + 1}/{max_tentativas}: {e}")
            if tentativa < max_tentativas - 1:
                import time
                wait_time = (tentativa + 1) * 15  # 15s, 30s, 45s
                print(f"⏸️ Aguardando {wait_time}s antes da próxima tentativa...")
                time.sleep(wait_time)
            else:
                raise
    
    if 'inlabs_session_cookie' not in s.cookies:
        raise ValueError("Falha ao obter cookie de sessão.")
    print("✅ Login bem-sucedido.")

    for secao_dou in secoes_para_buscar:
        print(f"\n--- Processando Seção: {secao_dou} ---")
        nome_arquivo_zip = f"{data_formatada}-{secao_dou}.zip"
        url_arquivo = f"{url_download_base}{data_formatada}&dl={nome_arquivo_zip}"
        print(f"🔗 URL de download: {url_arquivo}")
        
        # Download com retry e timeout
        for tentativa_download in range(3):
            try:
                response_arquivo = s.get(url_arquivo, timeout=45)  # 45s timeout para download
                break
            except (requests.exceptions.ConnectTimeout, requests.exceptions.ReadTimeout) as e:
                print(f"⏰ Timeout no download, tentativa {tentativa_download + 1}/3: {e}")
                if tentativa_download < 2:
                    import time
                    time.sleep(10)  # Aguarda 10s
                else:
                    raise
        
        if response_arquivo.status_code == 404:
            print(f"⚠️ Arquivo para a seção {secao_dou} não encontrado. Pulando.")
            continue
        response_arquivo.raise_for_status()
        
        # Verificar o tipo de conteúdo recebido
        content_type = response_arquivo.headers.get('Content-Type', 'desconhecido')
        content_length = len(response_arquivo.content)
        print(f"📋 Tipo de conteúdo: {content_type}")
        print(f"📏 Tamanho do arquivo: {content_length} bytes")
        
        # Verificar se o conteúdo parece ser HTML (erro)
        if response_arquivo.content.startswith(b'<'):
            print(f"❌ ERRO: O servidor retornou HTML em vez de ZIP!")
            print(f"Primeiros 500 caracteres da resposta:")
            try:
                print(response_arquivo.content[:500].decode('utf-8', errors='ignore'))
            except:
                print("(não foi possível decodificar o conteúdo)")
            continue
            
        print(f"✅ Download do .zip da seção {secao_dou} concluído.")

        try:
            zip_in_memory = io.BytesIO(response_arquivo.content)
            with zipfile.ZipFile(zip_in_memory, 'r') as zip_ref:
                lista_arquivos_xml = [f for f in zip_ref.namelist() if f.lower().endswith('.xml')]
                if not lista_arquivos_xml:
                    print(f"⚠️ Nenhum arquivo .xml encontrado no .zip da seção {secao_dou}.")
                    continue
                print(f"Encontrados {len(lista_arquivos_xml)} arquivos XML para processar.")

                for nome_do_xml in lista_arquivos_xml:
                    with zip_ref.open(nome_do_xml) as xml_file:
                        try:
                            # ### LÓGICA DE PARSE CORRIGIDA E COMPLETA ###
                            tree = ET.parse(xml_file)
                            root = tree.getroot() # A raiz é <xml>

                            # Encontramos o elemento <article> dentro da raiz <xml>
                            article = root.find('article')
                            if article is None:
                                continue # Pula para o próximo arquivo se não encontrar a tag article

                            dados_ato = {
                                # Atributos da tag <article>
                                'secao_dou': secao_dou,
                                'id': article.get('id'),
                                'id_materia': article.get('idMateria'),
                                'nome_materia': article.get('name'),
                                'orgao_materia': article.get('artCategory'),
                                'tipo_ato': article.get('artType'),
                                'data_publicacao': article.get('pubDate'),
                                'edicao_num': article.get('editionNumber'),
                                'pagina_num': article.get('numberPage'),
                                'link_pdf_pagina': article.get('pdfPage'),
                            }
                            
                            # Conteúdo das tags filhas dentro de <body>
                            body = article.find('body')
                            if body is not None:
                                dados_ato['identifica'] = body.find('Identifica').text if body.find('Identifica') is not None else None
                                dados_ato['ementa'] = body.find('Ementa').text if body.find('Ementa') is not None else None
                                dados_ato['texto_html'] = body.find('Texto').text if body.find('Texto') is not None else None
                                dados_ato['assinatura'] = body.find('Assinatura').text if body.find('Assinatura') is not None else None
                                dados_ato['cargo_assinatura'] = body.find('Cargo').text if body.find('Cargo') is not None else None
                            
                            todos_os_atos.append(dados_ato)

                        except ET.ParseError:
                            print(f"  - Aviso: arquivo {nome_do_xml} corrompido ou mal-formado. Ignorando.")
                            continue
        except zipfile.BadZipFile:
            print(f"❌ ERRO: Arquivo baixado não é um ZIP válido para a seção {secao_dou}!")
            continue
        except Exception as zip_error:
            print(f"❌ ERRO ao processar ZIP da seção {secao_dou}: {zip_error}")
            continue
    if todos_os_atos:
        df_diario_completo = pd.DataFrame(todos_os_atos)
        print(f"\n✅ DataFrame bruto final criado! Total de {len(df_diario_completo)} publicações de todas as seções.")

        print("Limpando o conteúdo HTML...")
        def limpar_html(conteudo_html):
            if not isinstance(conteudo_html, str): return ""
            soup = BeautifulSoup(conteudo_html, 'html.parser')
            return soup.get_text(separator=' ', strip=True)

        df_diario_completo['texto_limpo'] = df_diario_completo['texto_html'].apply(limpar_html)
        print("✅ Coluna 'texto_limpo' criada.")
    else:
        print("⚠️ Nenhuma publicação encontrada em nenhuma das seções processadas.")

except Exception as e:
    print(f"❌ Ocorreu um erro inesperado no processo: {e}")
    print("❌ ERRO CRÍTICO: Não enviando emails devido ao erro no processamento.")
    sys.exit(1)

df_diario_completo['orgao'] = df_diario_completo['orgao_materia'].str.split('/').str[0].str.strip()



# --- CONFIGURAÇÃO DA API GEMINI (google.generativeai) ---
import google.generativeai as genai

print("\n--- Configurando API do Gemini ---")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
try:
    genai.configure(api_key=GEMINI_API_KEY)
    print("API Key do Gemini configurada.")
except Exception as e_apikey:
    print(f"ERRO ao configurar API Key do Gemini: {e_apikey}")
    print("❌ ERRO CRÍTICO: Não é possível continuar sem a API do Gemini.")
    sys.exit(1)

# Modelo Gemini
MODELO_GEMINI = 'gemini-2.5-flash'  # Modelo mais recente com maior capacidade

# Configurações avançadas de retry
MAX_RETRY_ATTEMPTS = 5  # 5 tentativas
BASE_RETRY_DELAY = 90   # 90 segundos base
SERVER_OVERLOAD_DELAY = 180  # 3 minutos para erro 503
MAX_INPUT_TOKENS = 1000000  # Limite conservador
TOKENS_PER_CHAR_ESTIMATE = 0.25  # ~4 caracteres por token

def estimar_tokens(texto):
    """Estima o número de tokens baseado no número de caracteres."""
    return int(len(texto) * TOKENS_PER_CHAR_ESTIMATE)

def truncar_contexto_se_necessario(contexto, max_tokens):
    """Trunca o contexto se exceder o limite de tokens."""
    tokens_estimados = estimar_tokens(contexto)
    if tokens_estimados <= max_tokens:
        return contexto, tokens_estimados
    
    # Calcula quantos caracteres cortar
    chars_por_token = 1 / TOKENS_PER_CHAR_ESTIMATE
    max_chars = int(max_tokens * chars_por_token)
    
    # Trunca e fecha JSON adequadamente
    contexto_truncado = contexto[:max_chars] + "...]"  # Fecha array JSON
    tokens_final = estimar_tokens(contexto_truncado)
    
    print(f"⚠️ Contexto truncado de {tokens_estimados} para {tokens_final} tokens")
    return contexto_truncado, tokens_final

print(f"Modelo Gemini definido como: {MODELO_GEMINI}")
print(f"Configurações de retry: {MAX_RETRY_ATTEMPTS} tentativas, delay base {BASE_RETRY_DELAY}s")


print(f"--- Módulo de Filtragem de Pautas do Diário Oficial ---")
print(f"Iniciado em: {pd.Timestamp.now(tz='America/Sao_Paulo').strftime('%Y-%m-%d %H:%M:%S %Z')}")



# --- 1. CONFIGURAÇÃO INICIAL ESSENCIAL (NLP e Stopwords) ---
print("\n--- 1. Configurando recursos de NLP e Stopwords ---")
try:
    nltk.data.find('tokenizers/punkt')
    nltk.data.find('corpora/stopwords')
    print("Recursos 'punkt' e 'stopwords' do NLTK verificados.")
except LookupError:
    print("Recursos do NLTK não encontrados. Baixando...")
    try:
        nltk.download('punkt', quiet=True)
        nltk.download('stopwords', quiet=True)
        print("Recursos 'punkt' e 'stopwords' do NLTK baixados.")
    except Exception as e_download:
        print(f"ERRO CRÍTICO ao baixar recursos do NLTK: {e_download}.")
        print("❌ ERRO CRÍTICO: Não é possível continuar sem os recursos do NLTK.")
        sys.exit(1)

nlp_spacy = None
try:
    nlp_spacy = spacy.load('pt_core_news_sm')
    print("Modelo 'pt_core_news_sm' do spaCy carregado.")
    nlp_spacy.max_length = 3000000

except OSError:
    print("ALERTA: Modelo 'pt_core_news_sm' do spaCy não encontrado. Lematização desabilitada.")
    print("   Execute: python -m spacy download pt_core_news_sm")
usar_spacy = nlp_spacy is not None

stopwords_pt = nltk.corpus.stopwords.words('portuguese')
stopwords_pt.extend([
    'nº', 'secretaria', 'sei', 'processo', 'despacho', 'portaria', 'resolução', 
    'decreto', 'art', 'gabinete', 'publicado', 'doc', 'pg', 'considerando',
    'lei', 'federal', 'estadual', 'inciso', 'parágrafo', 'conforme', 'interessado', 
    'assunto', 'exercício', 'sfa', 'ii', 'objeto', 'np', 'cnpj', 'ltda', 'silva', 
    'rf', 'data', 'iii', 'cfoc', 'gov', 'br', 'documento', 'artigo', 'presente', 
    'dia', 'rua', 'cpf', 'real', 'nome', 'santo', 'xxx.xxx', 'anexo', 'ministério'
])
print(f"Stopwords carregadas e personalizadas. Total: {len(stopwords_pt)}")

# --- 2. FUNÇÕES DE PRÉ-PROCESSAMENTO E LIMPEZA DE TEXTO ---
print("\n--- 2. Definindo funções de pré-processamento e limpeza ---")
def preprocessar_texto_para_filtro(texto_original, nlp_model_spacy, lista_stopwords, usar_lematizador_spacy):
    if not isinstance(texto_original, str):
        return []
    texto_limpo = texto_original.lower()
    texto_limpo = re.sub(r'[^\w\s]', ' ', texto_limpo)
    texto_limpo = re.sub(r'\d+', ' ', texto_limpo)
    texto_limpo = re.sub(r'\s+', ' ', texto_limpo).strip()
    
    tokens_processados = []
    if usar_lematizador_spacy and nlp_model_spacy:
        doc_spacy = nlp_model_spacy(texto_limpo)
        tokens_processados = [
            token.lemma_.lower() for token in doc_spacy 
            if not token.is_stop and token.lemma_.lower() not in lista_stopwords and len(token.lemma_.strip()) > 2
        ]
    else:
        tokens_nltk = nltk.word_tokenize(texto_limpo, language='portuguese')
        stemmer = nltk.stem.RSLPStemmer()
        tokens_processados = [
            stemmer.stem(token) for token in tokens_nltk 
            if token not in lista_stopwords and len(token.strip()) > 2
        ]
    return tokens_processados

def remover_caracteres_de_controle(texto):
    if not isinstance(texto, str):
        return ""
    return "".join(char for char in texto if unicodedata.category(char)[0] != 'C' or char in ['\n', '\r', '\t'])


# --- 3. CARREGAMENTO E DIVISÃO DAS REGRAS DE FILTRAGEM (NOVA LÓGICA D.O.U.) ---
print("\n--- 3. Carregando e dividindo regras de filtragem ---")
SCRIPT_DIRECTORY = os.path.dirname(os.path.abspath(__file__))
NOME_ARQUIVO_REGRAS = os.path.join(SCRIPT_DIRECTORY, "regras_douseta.csv")
COLUNA_TERMO_CSV = 'Termo'
COLUNA_FORCA_CSV = 'Forca'
COLUNA_CATEGORIA_CSV = 'Categoria'

df_regras_crise = pd.DataFrame()
df_regras_propositivas = pd.DataFrame()
df_regras_descarte = pd.DataFrame()

try:
    df_regras_completo = pd.read_csv(NOME_ARQUIVO_REGRAS, sep=';', encoding='latin1')
    print(f"Regras carregadas de '{NOME_ARQUIVO_REGRAS}' com sucesso.")
    
    colunas_necessarias = [COLUNA_TERMO_CSV, COLUNA_FORCA_CSV, COLUNA_CATEGORIA_CSV]
    if not all(col in df_regras_completo.columns for col in colunas_necessarias):
        raise ValueError(f"CSV deve conter as colunas: {colunas_necessarias}")
            
    df_regras_completo[COLUNA_TERMO_CSV] = df_regras_completo[COLUNA_TERMO_CSV].astype(str).str.lower().str.strip()
    df_regras_completo[COLUNA_FORCA_CSV] = pd.to_numeric(df_regras_completo[COLUNA_FORCA_CSV], errors='coerce')
    df_regras_completo[COLUNA_CATEGORIA_CSV] = df_regras_completo[COLUNA_CATEGORIA_CSV].astype(str).str.lower().str.strip()
    df_regras_completo.dropna(subset=colunas_necessarias, inplace=True)

    df_regras_crise = df_regras_completo[df_regras_completo[COLUNA_CATEGORIA_CSV] == 'crise'].copy()
    df_regras_propositivas = df_regras_completo[df_regras_completo[COLUNA_CATEGORIA_CSV] == 'propositiva'].copy()
    df_regras_descarte = df_regras_completo[df_regras_completo[COLUNA_FORCA_CSV] < 0].copy()
    
    print(f"{len(df_regras_crise)} regras de 'crise' carregadas.")
    print(f"{len(df_regras_propositivas)} regras de 'pauta propositiva' carregadas.")
    print(f"{len(df_regras_descarte)} regras de 'descarte' (força negativa) carregadas.")
except Exception as e:
    print(f"ERRO CRÍTICO ao carregar regras: {e}. O script será encerrado.")
    print("❌ ERRO CRÍTICO: Não é possível continuar sem as regras de filtragem.")
    sys.exit(1)

# --- 4. FUNÇÃO DE APLICAÇÃO DO FILTRO E PONTUAÇÃO (NOVA LÓGICA D.O.U.) ---
print("\n--- 4. Definindo nova função de aplicação do filtro e pontuação ---")
LIMIAR_PONTUACAO_CRISE = 20.0
LIMIAR_PONTUACAO_PROPOSITIVA = 25.0
LIMIAR_PONTUACAO_DESCARTE = -10.0

def _calcular_pontuacao_categoria(texto_processado_str, tokens_processados, df_regras_categoria):
    pontuacao = 0.0
    for _, regra in df_regras_categoria.iterrows():
        termo = str(regra[COLUNA_TERMO_CSV])
        forca = float(regra[COLUNA_FORCA_CSV])
        if (' ' in termo and termo in texto_processado_str) or (' ' not in termo and termo in tokens_processados):
            pontuacao += forca
    return pontuacao

def aplicar_filtro_e_pontuar_dou(texto_original):
    tokens = preprocessar_texto_para_filtro(texto_original, nlp_spacy, stopwords_pt, usar_spacy)
    texto_str = " ".join(tokens)

    pontuacao_descarte = _calcular_pontuacao_categoria(texto_str, tokens, df_regras_descarte)
    if pontuacao_descarte <= LIMIAR_PONTUACAO_DESCARTE:
        return False, 0.0, 0.0

    pontuacao_crise = _calcular_pontuacao_categoria(texto_str, tokens, df_regras_crise)
    pontuacao_propositiva = _calcular_pontuacao_categoria(texto_str, tokens, df_regras_propositivas)
    
    passou = (pontuacao_crise >= LIMIAR_PONTUACAO_CRISE) or (pontuacao_propositiva >= LIMIAR_PONTUACAO_PROPOSITIVA)
    
    return passou, pontuacao_crise, pontuacao_propositiva


# --- 5. APLICAÇÃO DO FILTRO NO DATAFRAME COMPLETO ---
print("\n\n--- 5. Aplicação do Filtro no DataFrame ---")
df_file_final_para_gemini = pd.DataFrame()

if 'df_diario_completo' not in locals() or df_diario_completo.empty:
    print("ERRO: A variável 'df_diario_completo' não foi encontrada ou está vazia.")
    print("❌ ERRO CRÍTICO: Não é possível continuar sem dados do diário oficial.")
    sys.exit(1)

if df_regras_crise.empty and df_regras_propositivas.empty:
    print("ALERTA: Nenhuma regra de 'crise' ou 'propositiva' carregada. O filtro de pontuação não será eficaz.")
else:
    # DEFINIÇÕES DE COLUNAS E VALORES PARA FILTRAGEM
    COLUNA_TEXTO = 'texto_limpo'
    COLUNA_ORGAO = 'orgao'
    ORGAOS_OBRIGATORIOS = [
        "Presidência da República", "Atos do Poder Judiciário", "Atos do Senado Federal", 
        "Atos do Congresso Nacional", "Atos do Poder Legislativo", "Atos do Poder Executivo"
    ]
    
    if COLUNA_TEXTO not in df_diario_completo.columns:
        print(f"ERRO: A coluna de texto '{COLUNA_TEXTO}' não foi encontrada no DataFrame.")
        print("❌ ERRO CRÍTICO: Não é possível continuar sem a coluna de texto.")
        sys.exit(1)

    # 1. Separar publicações de órgãos obrigatórios
    df_obrigatorios = pd.DataFrame()
    df_para_filtrar = df_diario_completo.copy()
    
    if COLUNA_ORGAO in df_diario_completo.columns:
        filtro_obrigatorios = df_diario_completo[COLUNA_ORGAO].isin(ORGAOS_OBRIGATORIOS)
        df_obrigatorios = df_diario_completo[filtro_obrigatorios].copy()
        df_para_filtrar = df_diario_completo[~filtro_obrigatorios].copy()
        print(f"{len(df_obrigatorios)} publicações de órgãos obrigatórios separadas.")

    # 2. Aplicar filtro de pontuação no restante
    print(f"Aplicando filtro de pontuação em {len(df_para_filtrar)} publicações...")
    resultados = df_para_filtrar[COLUNA_TEXTO].apply(aplicar_filtro_e_pontuar_dou)
    
    df_resultados_pontuacao = pd.DataFrame(resultados.tolist(), index=df_para_filtrar.index, columns=['passou', 'p_crise', 'p_prop'])
    df_com_pontuacao = pd.concat([df_para_filtrar, df_resultados_pontuacao], axis=1)
    
    df_passaram_filtro = df_com_pontuacao[df_com_pontuacao['passou'] == True].copy()
    print(f"{len(df_passaram_filtro)} publicações passaram no filtro de pontuação.")
    
    # 3. Preparar DataFrames para união
    df_obrigatorios['tipo_selecao'] = 'Obrigatória'
    df_passaram_filtro['tipo_selecao'] = 'Pontuação'

    # 4. Unir os resultados
    df_file_final_para_gemini = pd.concat([df_obrigatorios, df_passaram_filtro], ignore_index=True)
    df_file_final_para_gemini.drop_duplicates(subset=[COLUNA_TEXTO], keep='first', inplace=True)
    
    print("\n--- Resultados Finais do Filtro ---")
    print(f"Total de publicações selecionadas para o Gemini: {len(df_file_final_para_gemini)}")


# =============================================================================
# ### ALTERAÇÃO ENEL ### (Filtro adicional leve, SEM mudar estrutura)
# Objetivo: reduzir ruído antes do Gemini mantendo 100% o pipeline original.
# =============================================================================
def _texto_concat_enel(row):
    partes = []
    for col in ['orgao', 'nome_materia', 'tipo_ato', 'ementa', 'texto_limpo', 'assinatura']:
        if col in row and isinstance(row[col], str) and row[col].strip():
            partes.append(row[col].lower())
    return " ".join(partes)

def _gate_enel(texto):
    if not isinstance(texto, str):
        return False
    t = texto.lower()

    # Sinal forte
    if "enel" in t:
        return True

    # Sinais institucionais (investigação/comissões/controle)
    sinais = [
        "investig", "apura", "fiscaliza", "auditoria", "irregular", "sanção", "penalidade",
        "responsabiliza", "processo administrativo",
        "agu", "cgu", "tcu",
        "comissão", "comite", "comitê", "grupo de trabalho", "força-tarefa", "forca-tarefa",
        "instituir", "designar", "nomear", "membros"
    ]

    # Setor energia (para casar com sinais)
    setor = ["energia", "energia elétrica", "distribuição", "concessionária", "concessionaria"]

    tem_sinal = any(s in t for s in sinais)
    tem_setor = any(s in t for s in setor)
    return tem_sinal and tem_setor

# Só aplica o gate se houver itens selecionados
if not df_file_final_para_gemini.empty:
    df_file_final_para_gemini['_texto_gate_enel'] = df_file_final_para_gemini.apply(_texto_concat_enel, axis=1)
    antes_gate = len(df_file_final_para_gemini)

    # Mantém sempre os "Obrigatórios" e aplica gate no restante:
    df_obrig = df_file_final_para_gemini[df_file_final_para_gemini.get('tipo_selecao', '') == 'Obrigatória'].copy()
    df_outros = df_file_final_para_gemini[df_file_final_para_gemini.get('tipo_selecao', '') != 'Obrigatória'].copy()
    if not df_outros.empty:
        df_outros = df_outros[df_outros['_texto_gate_enel'].apply(_gate_enel)].copy()

    df_file_final_para_gemini = pd.concat([df_obrig, df_outros], ignore_index=True)
    df_file_final_para_gemini.drop(columns=['_texto_gate_enel'], inplace=True, errors='ignore')

    print(f"### ENEL GATE ### Itens para Gemini: {antes_gate} -> {len(df_file_final_para_gemini)}")


# --- 6. PREPARAÇÃO DO CONTEXTO JSON PARA A API GEMINI (VERSÃO 2.0) ---
print("\n--- 6. Preparando o contexto JSON para o Gemini ---")
contexto_json_para_api = ""

if not df_file_final_para_gemini.empty:
    # 1. Defina as colunas exatas que queremos enviar para a IA.
    COLUNAS_PARA_JSON = [
        'orgao',
        'nome_materia',
        'tipo_ato',
        'ementa',
        'texto_limpo',
        'link_pdf_pagina',
        'assinatura',
        'tipo_selecao' # Mantendo esta coluna para a IA saber por que a pauta foi selecionada
    ]

    # 2. Garanta que todas as colunas existem antes de tentar usá-las.
    colunas_existentes = [col for col in COLUNAS_PARA_JSON if col in df_file_final_para_gemini.columns]
    if len(colunas_existentes) != len(COLUNAS_PARA_JSON):
        print(f"ALERTA: Algumas colunas para o JSON não foram encontradas no DataFrame.")
        print(f"Colunas solicitadas: {COLUNAS_PARA_JSON}")
        print(f"Colunas encontradas: {colunas_existentes}")

    # 3. Crie um DataFrame apenas com as colunas desejadas.
    df_para_json = df_file_final_para_gemini[colunas_existentes].copy()
    
    # TRATAMENTO DE CAMPOS VAZIOS/NULL PARA MELHOR APRESENTAÇÃO
    # Substitui valores null/NaN por strings vazias para campos opcionais
    df_para_json['assinatura'] = df_para_json['assinatura'].fillna('')
    df_para_json['ementa'] = df_para_json['ementa'].fillna('')
    
    # Remove registros sem nome_materia (título obrigatório)
    df_para_json = df_para_json[df_para_json['nome_materia'].notna()]
    df_para_json = df_para_json[df_para_json['nome_materia'].str.strip() != '']
    
    if df_para_json.empty:
        print("⚠️ Nenhum registro válido após limpeza - todos sem nome_materia")
        contexto_json_para_api = ""
    else:
        print(f"✅ {len(df_para_json)} registros válidos após limpeza de campos vazios")

        # 4. Converta o DataFrame para uma string JSON.
        # 'orient=records' cria uma lista de dicionários, onde cada dicionário é uma linha.
        # 'force_ascii=False' garante que caracteres como 'ç' e 'ã' sejam mantidos corretamente.
        contexto_json_para_api = df_para_json.to_json(
            orient='records', 
            indent=2,
            force_ascii=False
        )
    
    # Controle inteligente de tokens para evitar rate limits
    contexto_limitado, tokens_finais = truncar_contexto_se_necessario(
        contexto_json_para_api, MAX_INPUT_TOKENS
    )
    
    print(f"Contexto JSON gerado: {tokens_finais} tokens estimados")
    print("Prévia do contexto:")
    print(contexto_limitado[:1000] + "\n...")
    
    contexto_json_para_api = contexto_limitado

else:
    print("Nenhuma publicação foi selecionada. Não há nada para enviar ao Gemini.")


# --- 7. CHAMADA À API GEMINI E ENVIO DE E-MAIL ---
print("\n--- 7. Chamando Gemini e Enviando Resultado por E-mail ---")

if contexto_json_para_api:
    

    # =============================================================================
    # ### ALTERAÇÃO ENEL ### (Prompt customizado CARAMURU/ENEL)
    # =============================================================================
    PROMPT_FINAL_PAUTAS = """
###SYSTEM ROLE###
Você é um assistente de pesquisa de uma consultoria com foco em relação governamentais e direito regulatório. O objetivo é identificar a publicação de normas legais, processos, determinações e a tramitação de propostas legislativas que tenham impacto para os negócios da empresa.

###INPUT###
*Estrutura dos Dados (JSON):*
Você receberá um array de objetos com as chaves: 
orgao, 
nome_materia, 
tipo_ato, 
ementa, 
texto_limpo, 
assinatura, 
tipo_selecao.

###ACTION###
*Sua Tarefa:*
Analise os objetos JSON e elabore um relatório de inteligência. Siga a formatação Markdown abaixo com extrema precisão. Sua resposta será enviada diretamente por e-mail, então comece diretamente com a primeira seção. Não coloque saudações ou despedidas, atenha-se ao relatório. 

*IMPORTANTE: NÃO inclua links no relatório. Apenas texto descritivo.*

---
## RESUMO EXECUTIVO

- *Instruções para esta seção:* Baseado nos itens onde tipo_selecao é 'Obrigatória'. Elabore um resumo executivo, separando e resumindo as publicações mais importantes, *sem usar a formatação de tópicos com hífens (-)*. Seja conciso e direto. São as decisões mais importantes que a Secretaria de Comunicação precisa saber.  
- *Formato Exato a Seguir:*
  - Comece com o nome do ato escolhido em *negrito*, seguido de dois pontos.
  - Escreva o corpo do texto explicativo. Se houver múltiplos pontos de destaque, pode detalhá-los com tópicos em *negrito*.
  - NÃO inclua links.

## CONTEXTO

- *O cliente é a Enel - uma empresa que atua nos segmentos de geração de energia renovável solar e fotovoltaica bem como de distribuição de energia - e suas subsidiárias (Enel São Paulo ou Eletropaulo, Enel Rio de Janeiro ou Ampla Energia, Enel Ceará ou Coelce, Enel Green Power, Enel X, entre outras). A principal receita da companhia advém da fase final do mercado de energia elétrica, distribuindo energia elétrica para consumidores residenciais, comerciais e industriais. *

## PONTOS SENSÍVEIS
- Analise *TODOS* os itens e identifique os atos com claro potencial de repercussão negativa. 
- *Inicie cada ponto sensível com uma numeração sequencial (1., 2., 3., etc.). Para cada ponto sensível, siga **exatamente* esta estrutura Markdown.
- Separe cada bloco de informação com *duas quebras de linha (\n\n)* para garantir que cada parte fique em linhas distintas no corpo do e-mail.
Modelo a seguir:
  *1. O título da decisão (sem pontuação no final)*

    Texto explicando o que a decisão representa e sua sensibilidade de risco aos negócios, usando a ementa e o texto_limpo.

    Fonte: Use tipo_ato de orgao.

  *2. O título da decisão (sem pontuação no final)*

    Texto explicando o que a decisão representa e sua sensibilidade de risco aos negócios, usando a ementa e o texto_limpo.

    Fonte: Use tipo_ato de orgao.
   
*Diretrizes de Análise:*
- *Hierarquia:* Atos da Presidência ou ministérios-chave (Fazenda, Justiça), especialmente com assinatura do Presidente, têm relevância imediata.
- *Escopo e Valor:* Dê prioridade a atos que afetam um grupo amplo da população ou um setor vital da economia. Valores acima de R$ 1 milhão são mais relevantes.
- *Natureza:* A criação de algo novo ('instituir', 'criar') é mais importante que a continuidade ('prorrogar', 'alterar').
- *Processo:* Use a ementa para triagem rápida, mas baseie sua análise final no texto_limpo.

--- PUBLICAÇÕES DO DIÁRIO OFICIAL EM FORMATO JSON ---

{contexto_combinado}
"""     

    prompt_para_api = PROMPT_FINAL_PAUTAS.format(contexto_combinado=contexto_json_para_api)
    print("Prompt final preparado para o Gemini.")
    
    # --- PAUSA PREVENTIVA E CHAMADA DA API COM RETRY INTELIGENTE ---
    print("⏸️  Aguardando 60 segundos para evitar conflitos de quota...")
    time.sleep(60)  # Pausa preventiva
    
    resposta_gemini_texto = None
    modelo_atual = MODELO_GEMINI
    gemini_sucesso = False
    
    for tentativa in range(MAX_RETRY_ATTEMPTS):
        try:
            print(f"🤖 Tentativa {tentativa + 1}/{MAX_RETRY_ATTEMPTS} - Chamando API do Gemini (modelo: {modelo_atual})...")
            
            modelo = genai.GenerativeModel(model_name=modelo_atual)
            resposta_gemini = modelo.generate_content(prompt_para_api)
            resposta_gemini_texto = aplicar_guardrails(resposta_gemini.text)
            print(f"✅ Análise da IA concluída com sucesso usando {modelo_atual}")
            gemini_sucesso = True
            break  # Sucesso, sai do loop
            
        except Exception as e:
            erro_str = str(e)
            print(f"❌ Erro na tentativa {tentativa + 1}: {erro_str[:100]}...")
            
            # Determina o tipo de erro e delay apropriado
            delay = BASE_RETRY_DELAY
            
            # Erro 503 - Servidor sobrecarregado
            if "503" in erro_str or "overloaded" in erro_str.lower() or "unavailable" in erro_str.lower():
                if tentativa < MAX_RETRY_ATTEMPTS - 1:
                    # Para erro 503, usa delay muito maior e tenta modelo alternativo
                    delay = SERVER_OVERLOAD_DELAY
                    
                    # A partir da 3ª tentativa, muda para modelo fallback
                    
                    print(f"⏱️  Servidor sobrecarregado. Aguardando {delay} segundos antes da próxima tentativa...")
                    time.sleep(delay)
                    continue
                    
            # Erro 429 - Rate limit / quota
            elif "429" in erro_str or "quota" in erro_str.lower() or "rate" in erro_str.lower() or "Resource exhausted" in erro_str:
                if tentativa < MAX_RETRY_ATTEMPTS - 1:
                    # Calcula delay com backoff exponencial
                    delay = BASE_RETRY_DELAY * (2 ** tentativa)
                    
                    # Extrai tempo sugerido do erro se disponível
                    retry_match = re.search(r'retry in ([0-9.]+)s', erro_str)
                    if retry_match:
                        suggested_delay = math.ceil(float(retry_match.group(1)))
                        delay = max(delay, suggested_delay)
                    
                    print(f"⏱️  Rate limit atingido. Aguardando {delay} segundos antes da próxima tentativa...")
                    time.sleep(delay)
                    continue
                    
            # Outros erros - delay padrão
            else:
                if tentativa < MAX_RETRY_ATTEMPTS - 1:
                    delay = BASE_RETRY_DELAY * (tentativa + 1)
                    print(f"⏱️  Erro genérico. Aguardando {delay} segundos antes da próxima tentativa...")
                    time.sleep(delay)
                    continue
            
            # Se chegou aqui e é a última tentativa, falhou
            if tentativa == MAX_RETRY_ATTEMPTS - 1:
                print("❌ Todas as tentativas falharam. Encerrando sem enviar e-mail.")
                print("\n⚠️ Email NÃO será enviado devido ao erro na análise.")
                gemini_sucesso = False
                break

    # --- SÓ ENVIA EMAIL SE GEMINI FOI BEM-SUCEDIDO E NÃO HOUVE ERROS CRÍTICOS ---
    if gemini_sucesso and resposta_gemini_texto and resposta_gemini_texto.strip():
        print("\n--- Preparando envio de e-mail ---")
        print("✅ Todos os critérios atendidos para envio de email.")
        # Verificação adicional de segurança - apenas para erros críticos do sistema
        if (resposta_gemini_texto.upper().startswith("ERRO:") or 
            resposta_gemini_texto.upper().startswith("FALHA:") or
            "ERRO CRÍTICO" in resposta_gemini_texto.upper() or
            "FALHA CRÍTICA" in resposta_gemini_texto.upper()):
            print("⚠️ Detectado erro na resposta do Gemini. Email NÃO será enviado.")
            print("\n⚠️ Email NÃO foi enviado - resposta contém indicadores de erro.")
        else:
            # Se Gemini disser SEM ACHADOS RELEVANTES, não envia
            if resposta_gemini_texto.strip().upper() == "SEM ACHADOS RELEVANTES":
                print("\n⚠️ Email NÃO foi enviado - SEM ACHADOS RELEVANTES.")
            else:
                GMAIL_USER = os.getenv('GMAIL_USER')
                GMAIL_APP_PASSWORD = os.getenv('GMAIL_APP_PASSWORD')
                
                # LISTA DE DESTINATÁRIOS - APENAS PEDRO CARAMURU (SETA)
                _recipients_1 = os.getenv('AUTOMATION_RECIPIENTS_1', '')
                EMAIL_DESTINATARIOS = [e.strip() for e in _recipients_1.split(',') if e.strip()] if _recipients_1 else [
                    "pedro.caramuru@setafsb.com.br",
                    "rui.lima@fsbholding.com.br"
                ]
                
                data_hoje = datetime.now().strftime("%d/%m/%Y")
                
                # =============================================================================
                # ### ALTERAÇÃO ENEL ### (assunto)
                # =============================================================================
                print("Entrega pelo painel de revisão. O executor legado não realiza disparos.")
    else:
        if not gemini_sucesso:
            print("\n⚠️ Email NÃO foi enviado - análise do Gemini falhou.")
        elif not resposta_gemini_texto or not resposta_gemini_texto.strip():
            print("\n⚠️ Email NÃO foi enviado - resposta do Gemini vazia ou inválida.")
        else:
            print("\n⚠️ Email NÃO foi enviado - critérios de envio não atendidos.")
            print("❌ CONFIRMAÇÃO: Nenhum email foi enviado - sem conteúdo relevante encontrado.")
