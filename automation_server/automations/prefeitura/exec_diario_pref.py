# === SCRIPT REATUALIZADO PARA USAR PLAYWRIGHT (Padrão RJ) ===
import os
import sys
import re
import json
import html
import time
import requests
import pandas as pd
import unicodedata
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from bs4 import BeautifulSoup
from dotenv import load_dotenv
from pathlib import Path

# NLP Libraries
import nltk
import spacy

# Gemini AI
import google.generativeai as genai

# Email Libraries
import markdown

# Carrega variáveis de ambiente do arquivo .env
load_dotenv()

# Guardrails editoriais
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
from core.guardrails import aplicar_guardrails
###############################################################################

def limpar_html_para_texto(conteudo_html):
    if not isinstance(conteudo_html, str):
        return ""
    texto_decodificado = html.unescape(conteudo_html)
    soup = BeautifulSoup(texto_decodificado, 'html.parser')
    return soup.get_text(separator=' ', strip=True)


def tabular_diario_aberto_html(html_content):
    """Converte a edicao HTML atual do DOSP em registros compatíveis com o pipeline."""
    soup = BeautifulSoup(html_content, 'html.parser')
    container = soup.select_one('.publicacoes.diarioaberto-conteudo') or soup
    registros = []
    veiculo_atual = ""
    orgao_atual = ""
    unidade_atual = ""

    for tag in container.find_all(['h1', 'h2', 'h3', 'article'], recursive=True):
        classes = tag.get('class', [])
        if tag.name == 'h1' and 'veiculoSecao' in classes:
            veiculo_atual = tag.get_text(' ', strip=True)
            unidade_atual = ""
            continue
        if tag.name == 'h2' and 'orgao' in classes:
            orgao_atual = tag.get_text(' ', strip=True)
            unidade_atual = ""
            continue
        if tag.name == 'h3' and 'unidade' in classes:
            unidade_atual = tag.get_text(' ', strip=True)
            continue
        if tag.name != 'article' or 'publicacao' not in classes:
            continue

        titulo = tag.select_one('.tipoDocumento')
        conteudo = tag.select_one('.conteudo')
        link_tag = titulo.find('a', href=True) if titulo else None
        documento = link_tag.get_text(' ', strip=True) if link_tag else ""
        link = link_tag['href'] if link_tag else ""
        conteudo_html = str(conteudo) if conteudo else str(tag)

        registros.append({
            'veiculo': veiculo_atual,
            'orgao': orgao_atual,
            'unidade': unidade_atual,
            'serie': titulo.get_text(' ', strip=True) if titulo else "",
            'processo': "",
            'documento': documento,
            'link': link,
            'conteudo': conteudo_html,
            'texto_limpo': limpar_html_para_texto(conteudo_html),
        })

    return pd.DataFrame(registros)


def buscar_e_processar_diario_oficial_json_legado(data=None):
    """
    Busca o Diário Oficial de SP em formato JSON (lista de objetos).
    A API JSON já retorna órgãos estruturados corretamente.
    Processa o HTML e retorna um DataFrame.
    """
    if data is None:
        fuso_horario_sp = ZoneInfo("America/Sao_Paulo")
        data = datetime.now(tz=fuso_horario_sp)

    data_formatada = data.strftime("%d%m%Y")
    url = f"https://arquip.prefeitura.sp.gov.br/Assets/diario_aberto/json/{data_formatada}.json"
    
    print(f"\n📅 Buscando Diário Oficial da Prefeitura de SP...")
    print(f"🕐 Data: {data.strftime('%d/%m/%Y')}")
    print(f"🔗 URL: {url}")
    
    try:
        response = requests.get(url, timeout=90)
        response.raise_for_status()
        
        lista_de_atos = response.json()

        if not isinstance(lista_de_atos, list) or not lista_de_atos:
            print("⚠️ Nenhum ato encontrado para esta data.")
            return None
            
        print(f"✅ Sucesso! {len(lista_de_atos)} publicações encontradas no JSON.")
        
        df_diario = pd.DataFrame(lista_de_atos)
        
        print("📄 Tratando conteúdo HTML para extrair texto limpo...")
        
        def limpar_html(conteudo_html):
            if not isinstance(conteudo_html, str): 
                return ""
            texto_decodificado = html.unescape(conteudo_html)
            soup = BeautifulSoup(texto_decodificado, 'html.parser')
            return soup.get_text(separator=' ', strip=True)

        df_diario['texto_limpo'] = df_diario['conteudo'].apply(limpar_html)
        
        print("✅ Coluna 'texto_limpo' criada com sucesso.")
        
        return df_diario

    except requests.exceptions.HTTPError as http_err:
        print(f"❌ ERRO HTTP: Não foi possível encontrar o diário. Status: {http_err}")
        return None
    except json.JSONDecodeError as json_err:
        print(f"❌ ERRO JSON: Formato corrompido - {json_err}")
        return None
    except Exception as e:
        print(f"❌ Erro inesperado: {e}")
        return None


def buscar_e_processar_diario_oficial(data=None):
    """
    Busca o Diario Oficial de SP no endpoint atual do Diario Aberto.
    Mantem fallback para o JSON legado quando ele ainda estiver disponivel.
    """
    if data is None:
        fuso_horario_sp = ZoneInfo("America/Sao_Paulo")
        data = datetime.now(tz=fuso_horario_sp)

    data_formatada_json = data.strftime("%d%m%Y")
    data_formatada_site = data.strftime("%d/%m/%Y")
    url_html_atual = (
        "https://diariooficial.prefeitura.sp.gov.br/"
        f"md_epubli_controlador.php?acao=edicao_consultar&formato=O&dta={data_formatada_site}"
    )
    url_json_legado = f"https://arquip.prefeitura.sp.gov.br/Assets/diario_aberto/json/{data_formatada_json}.json"

    print("\nBuscando Diario Oficial da Prefeitura de SP...")
    print(f"Data: {data_formatada_site}")
    print(f"URL atual: {url_html_atual}")

    try:
        response = requests.get(url_html_atual, timeout=120)
        response.raise_for_status()
        df_diario = tabular_diario_aberto_html(response.text)
        if not df_diario.empty:
            print(f"Sucesso! {len(df_diario)} publicacoes encontradas no HTML oficial.")
            return df_diario
        print("HTML oficial retornou vazio. Tentando JSON legado...")
    except requests.exceptions.HTTPError as http_err:
        print(f"ERRO HTTP no HTML oficial: {http_err}")
    except Exception as exc:
        print(f"Erro inesperado no HTML oficial: {exc}")

    print(f"URL legado: {url_json_legado}")
    try:
        response = requests.get(url_json_legado, timeout=90)
        response.raise_for_status()

        lista_de_atos = response.json()
        if not isinstance(lista_de_atos, list) or not lista_de_atos:
            print("Nenhum ato encontrado para esta data no JSON legado.")
            return None

        print(f"Sucesso! {len(lista_de_atos)} publicacoes encontradas no JSON legado.")
        df_diario = pd.DataFrame(lista_de_atos)
        df_diario['texto_limpo'] = df_diario['conteudo'].apply(limpar_html_para_texto)
        return df_diario
    except requests.exceptions.HTTPError as http_err:
        print(f"ERRO HTTP no JSON legado: {http_err}")
        return None
    except json.JSONDecodeError as json_err:
        print(f"ERRO JSON no JSON legado: {json_err}")
        return None
    except Exception as exc:
        print(f"Erro inesperado no JSON legado: {exc}")
        return None


def buscar_e_processar_diario_oficial_com_fallback(data=None):
    """
    Tenta buscar o diário de hoje e dos últimos 6 dias (fallback).
    """
    if data is None:
        fuso_horario_sp = ZoneInfo("America/Sao_Paulo")
        data = datetime.now(tz=fuso_horario_sp)
    
    # Tenta hoje + 6 dias anteriores
    for dias_atras in range(7):
        data_teste = data - timedelta(days=dias_atras)
        print(f"\n{'='*60}")
        print(f"Tentativa {dias_atras + 1}/7: {data_teste.strftime('%d/%m/%Y (%A)')}")
        print(f"{'='*60}")
        
        df_result = buscar_e_processar_diario_oficial(data_teste)
        
        if df_result is not None:
            print(f"\n✅ Diário encontrado! Retornando dados...")
            return df_result
    
    # Se chegou aqui, nenhuma data funcionou
    print(f"\n❌ Nenhum diário encontrado nas últimas 7 tentativas.")
    print("Possíveis motivos: feriados prolongados, fim de semana, ou problemas no servidor.")
    return None
        
# --- Execução do Código ---
if __name__ == "__main__":
    
    df_diario_completo = buscar_e_processar_diario_oficial_com_fallback()
    
    if df_diario_completo is not None:
        print("\n--- ANÁLISE DO DATAFRAME GERADO ---")
        print(f"Total de publicações: {len(df_diario_completo)}")
        print(f"Colunas disponíveis: {df_diario_completo.columns.tolist()}")
        
        print("\n--- Exibindo as 5 primeiras linhas do DataFrame ---")
        with pd.option_context('display.max_rows', 5, 'display.max_columns', None, 'display.width', 200):
            print(df_diario_completo.head())
            
        print("\n--- Exemplo do conteúdo da primeira publicação ---")
        if not df_diario_completo.empty:
            print(df_diario_completo.loc[0, 'texto_limpo'])

# Verificar e renomear colunas para padronização
if df_diario_completo is not None and not df_diario_completo.empty:
    # Renomeia colunas do JSON para formato padrão
    df_diario_completo = df_diario_completo.rename(columns={
        'veiculo': 'Veículo',
        'orgao': 'Órgão',
        'unidade': 'Unidade',
        'serie': 'Série',
        'processo': 'Processo',
        'documento': 'Documento',
        'link': 'Link',
        'texto_limpo': 'texto'
    })
    
    # DEBUG: Mostra órgãos únicos encontrados
    if 'Órgão' in df_diario_completo.columns:
        orgaos_unicos = df_diario_completo['Órgão'].unique()
        print(f"\n🔍 DEBUG - Órgãos únicos no DataFrame ({len(orgaos_unicos)}):")
        for org in orgaos_unicos[:15]:
            print(f"   • {org}")
else:
    print("⚠️ DataFrame vazio ou None - criando DataFrame padrão para continuar processamento")
    df_diario_completo = pd.DataFrame([{
        'Veículo': 'Sistema',
        'Órgão': 'Automação',
        'Unidade': 'N/A', 
        'Série': 'N/A',
        'Processo': 'N/A',
        'Documento': 'Nenhuma publicação encontrada para hoje',
        'Link': 'N/A',
        'texto': 'Não foram encontradas publicações no Diário Oficial para esta data. Possível motivo: feriado, fim de semana ou falha temporária no sistema.'
    }])

# --- CONFIGURAÇÃO DA API DO GEMINI ---
print("\n--- Configurando API do Gemini ---")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

if not GEMINI_API_KEY:
    print("ERRO CRÍTICO: A variável de ambiente GEMINI_API_KEY não foi encontrada ou está vazia.")
    sys.exit("Encerrando: Chave de API ausente.") # Encerra o script
else:
    print(f"API Key encontrada. Comprimento: {len(GEMINI_API_KEY)} caracteres.")
    print(f"Verificação da chave: Inicia com '{GEMINI_API_KEY[:4]}' e termina com '{GEMINI_API_KEY[-4:]}'.")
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
#########################################################################################################


# --- 1. CONFIGURAÇÃO INICIAL ESSENCIAL (NLP e Stopwords) ---
print("\n--- 1. Configurando recursos de NLP e Stopwords ---")
try:
    nltk.data.find('tokenizers/punkt')
    nltk.data.find('corpora/stopwords')
except LookupError as e_nltk:
    print(f"AVISO: Recurso do NLTK nao encontrado. Tentando baixar... Detalhe: {e_nltk}")
    try:
        nltk.download('punkt', quiet=True)
        nltk.download('stopwords', quiet=True)
        print("Recursos 'punkt' e 'stopwords' do NLTK baixados/verificados.")
    except Exception as e_download:
        print(f"ERRO CRÍTICO ao baixar recursos do NLTK: {e_download}. O script pode não funcionar corretamente.")

nlp_spacy = None
try:
    nlp_spacy = spacy.load('pt_core_news_sm')
    # Aumentar limite máximo para textos longos (2MB)
    nlp_spacy.max_length = 2000000
    print("Modelo 'pt_core_news_sm' do spaCy carregado com limite estendido.")
except OSError:
    print("ALERTA: Modelo 'pt_core_news_sm' do spaCy não encontrado.")
    print("  Execute: python -m spacy download pt_core_news_sm")
    print("  Lematização com spaCy estará desabilitada. Usando NLTK Stemmer se aplicável.")
usar_spacy = nlp_spacy is not None
##############################################################################################################


stopwords_pt = []
try:
    stopwords_pt = nltk.corpus.stopwords.words('portuguese')
    stopwords_pt.extend([ # MANTENHA SUA LISTA DE STOPWORDS ATUALIZADA
        'nº', 'secretaria', 'municipal', 'prefeitura', 'sei', 'processo',
        'despacho', 'portaria', 'resolução', 'decreto', 'art', 'gabinete',
        'prefeito', 'secretário', 'publicado', 'doc', 'pg', 'considerando',
        'lei', 'federal', 'estadual', 'inciso', 'parágrafo',
        'conforme', 'interessado', 'assunto', 'exercício',
        'sfa', 'ii', 'objeto', 'np', 'cnpj', 'ltda', 'silva', 'rf', 'smc', 'data', 'iii', 'cfoc',
        'sp', 'gov', 'br', 'paulo', 'cidade', 'município', 'documento', 'artigo', 'presente', 'dia',
        'rua', 'cpf', 'real', 'nome', 'santo', 'xxx.xxx', 'anexo'
    ])
    print(f"Stopwords carregadas e personalizadas. Total: {len(stopwords_pt)}")
except Exception as e:
    print(f"ALERTA: Erro ao carregar stopwords do NLTK: {e}. A lista de stopwords pode estar incompleta.")
###########################################################################################################################

# --- 2. FUNÇÃO DE PRÉ-PROCESSAMENTO DE TEXTO ---
print("\n--- 2. Definindo função de pré-processamento ---")
def preprocessar_texto_para_filtro(texto_original, nlp_model_spacy, lista_stopwords, usar_lematizador_spacy):
    if not isinstance(texto_original, str):
        texto_original = ""
    
    # Limitar tamanho do texto para evitar erros de memória
    # Truncar para 900.000 caracteres (seguro para spaCy) preservando palavras completas
    MAX_CHARS = 900000
    if len(texto_original) > MAX_CHARS:
        print(f"  AVISO: Texto muito longo ({len(texto_original)} chars). Truncando para {MAX_CHARS} chars.")
        # Encontrar último espaço antes do limite para não cortar palavras
        pos_truncar = texto_original.rfind(' ', 0, MAX_CHARS)
        if pos_truncar == -1:  # Fallback se não encontrar espaço
            pos_truncar = MAX_CHARS
        texto_original = texto_original[:pos_truncar]
    
    texto_limpo = texto_original.lower()
    # Regex de limpeza
    texto_limpo = re.sub(r'\d{4}\.\d{4}\/\d{7}-\d{1}', ' ', texto_limpo)
    texto_limpo = re.sub(r'\d{3}\.\*{3}\.\*{3}-\*{2}', ' ', texto_limpo)
    texto_limpo = re.sub(r'n[ºo\.\s]*\d{1,3}\.\d{3}\/\d{4}', ' ', texto_limpo, flags=re.IGNORECASE)
    texto_limpo = re.sub(r'n[ºo\.\s]*\d{2}\.\d{3}\.\d{3}\/\d{4}-\d{2}', ' ', texto_limpo, flags=re.IGNORECASE)
    texto_limpo = re.sub(r'\d{1,2}\/\d{1,2}\/\d{4}', ' ', texto_limpo)
    texto_limpo = re.sub(r'\bxxx\b', ' ', texto_limpo, flags=re.IGNORECASE)
    # Limpeza genérica
    texto_limpo = re.sub(r'[^\w\s]', ' ', texto_limpo)
    texto_limpo = re.sub(r'\d+', ' ', texto_limpo)
    texto_limpo = re.sub(r'\s+', ' ', texto_limpo).strip()
    tokens_processados = []
    if usar_lematizador_spacy and nlp_model_spacy:
        try:
            doc_spacy = nlp_model_spacy(texto_limpo)
            for token_spacy in doc_spacy:
                if not token_spacy.is_stop and token_spacy.lemma_.lower() not in [sw.lower() for sw in lista_stopwords] and len(token_spacy.lemma_.strip()) > 1:
                    tokens_processados.append(token_spacy.lemma_.lower())
        except (ValueError, MemoryError) as e:
            print(f"  ERRO spaCy: {str(e)[:100]}... Fallback para NLTK.")
            # Fallback para NLTK em caso de erro
            try:
                tokens_nltk = nltk.word_tokenize(texto_limpo, language='portuguese')
                stemmer = nltk.stem.RSLPStemmer()
                for token in tokens_nltk:
                    token_lower = token.lower()
                    if token_lower not in [sw.lower() for sw in lista_stopwords] and len(token_lower.strip()) > 1:
                        tokens_processados.append(stemmer.stem(token_lower))
            except Exception as e_nltk:
                print(f"  ERRO NLTK fallback: {e_nltk}. Usando tokens simples.")
                # Fallback final: split simples
                palavras_simples = texto_limpo.split()
                tokens_processados = [p for p in palavras_simples if len(p) > 2 and p not in lista_stopwords]
    else:
        tokens_nltk = nltk.word_tokenize(texto_limpo, language='portuguese')
        stemmer = nltk.stem.RSLPStemmer()
        for token in tokens_nltk:
            token_lower = token.lower()
            if token_lower not in [sw.lower() for sw in lista_stopwords] and len(token_lower.strip()) > 1:
                tokens_processados.append(stemmer.stem(token_lower))
    return tokens_processados

#########################################################################################
# --- 3. CARREGAMENTO DAS REGRAS DE FILTRAGEM (Seu "PASSO 8") ---
print("\n--- 3. Carregando regras de filtragem do CSV ---")


SCRIPT_DIRECTORY = os.path.dirname(os.path.abspath(__file__))
NOME_ARQUIVO_REGRAS = os.path.join(SCRIPT_DIRECTORY, "regras_prefeitura.csv")


COLUNA_TERMO_FRASE_CSV = 'Termo/Frase/Padrão'
COLUNA_TIPO_CSV = 'Tipo'
COLUNA_FORCA_CSV = 'Força Estimada (1-5)'
df_regras_filtro = pd.DataFrame()
try:
    df_regras_filtro = pd.read_csv(NOME_ARQUIVO_REGRAS, sep=';', encoding='latin1')
    print(f"Regras carregadas de '{NOME_ARQUIVO_REGRAS}' com sucesso.")
    colunas_necessarias_csv = [COLUNA_TERMO_FRASE_CSV, COLUNA_TIPO_CSV, COLUNA_FORCA_CSV]
    for col_csv in colunas_necessarias_csv:
        if col_csv not in df_regras_filtro.columns:
            col_encontrada = None
            for actual_col in df_regras_filtro.columns:
                if actual_col.lower().replace(" ", "") == col_csv.lower().replace(" ", ""):
                    col_encontrada = actual_col; break
            if col_encontrada:
                print(f"AVISO: Coluna '{col_csv}' não encontrada. Usando similar: '{col_encontrada}'.")
                df_regras_filtro.rename(columns={col_encontrada: col_csv}, inplace=True)
            else:
                raise ValueError(f"Coluna '{col_csv}' não encontrada. Colunas no CSV: {df_regras_filtro.columns.tolist()}")
    if pd.api.types.is_string_dtype(df_regras_filtro[COLUNA_TERMO_FRASE_CSV]):
        df_regras_filtro[COLUNA_TERMO_FRASE_CSV] = df_regras_filtro[COLUNA_TERMO_FRASE_CSV].astype(str).str.lower().str.strip()
    df_regras_filtro[COLUNA_FORCA_CSV] = pd.to_numeric(df_regras_filtro[COLUNA_FORCA_CSV], errors='coerce')
    df_regras_filtro.dropna(subset=[COLUNA_FORCA_CSV, COLUNA_TERMO_FRASE_CSV], inplace=True)
    df_regras_filtro = df_regras_filtro[df_regras_filtro[COLUNA_TERMO_FRASE_CSV] != '']
    if df_regras_filtro.empty: print("ALERTA: Nenhuma regra válida carregada do CSV após limpeza.")
    else: print(f"{len(df_regras_filtro)} regras válidas carregadas.")
except FileNotFoundError: print(f"ERRO CRÍTICO: Arquivo de regras '{NOME_ARQUIVO_REGRAS}' não encontrado.")
except ValueError as ve: print(f"ERRO CRÍTICO ao carregar/validar regras: {ve}.")
except Exception as e: print(f"ERRO inesperado ao carregar regras: {e}.")

##############################################################################################################


# --- 4. FUNÇÃO DE APLICAÇÃO DO FILTRO E PONTUAÇÃO ---
print("\n--- 4. Definindo função de aplicação do filtro e pontuação ---")
LIMIAR_PONTUACAO_FILTRO = 15.0 # AJUSTE CONFORME SEUS TESTES
LIMIAR_PONTUACAO_NEGATIVA = -10.0 # Limiar negativo: se a SOMA dos pontos negativos for MENOR ou IGUAL a este valor, a decisão é eliminada.

def aplicar_filtro_e_pontuar(texto_decisao_original, df_regras, limiar_pontuacao_positivo, limiar_pontuacao_negativo,
                             nlp_model_spacy_local, lista_stopwords_local, usar_lematizador_spacy_local):
    """
    Aplica regras de filtragem, considerando um limiar negativo para descarte imediato.
    """
    if df_regras.empty: return False, 0

    tokens_decisao_processados = preprocessar_texto_para_filtro(
        texto_decisao_original, nlp_model_spacy_local,
        lista_stopwords_local, usar_lematizador_spacy_local
    )
    texto_decisao_processado_str = " ".join(tokens_decisao_processados)
    
    pontuacao_total = 0.0
    pontuacao_negativa_acumulada = 0.0 # Variável para somar apenas os pontos negativos

    for _, regra_atual in df_regras.iterrows():
        termo_da_regra = str(regra_atual[COLUNA_TERMO_FRASE_CSV])
        forca_da_regra = float(regra_atual[COLUNA_FORCA_CSV])
        
        match_encontrado = False
        if ' ' in termo_da_regra:
            if termo_da_regra in texto_decisao_processado_str: match_encontrado = True
        else:
            if termo_da_regra in tokens_decisao_processados: match_encontrado = True
            
        if match_encontrado:
            # Sempre soma na pontuação total
            pontuacao_total += forca_da_regra
            
            # Se a regra for negativa, também soma na pontuação negativa acumulada
            if forca_da_regra < 0:
                pontuacao_negativa_acumulada += forca_da_regra
                
                # VERIFICAÇÃO IMEDIATA: Se a soma negativa já atingiu o limiar, descarte e pare.
                if pontuacao_negativa_acumulada <= limiar_pontuacao_negativo:
                    # Retorna False imediatamente (não passou) e a pontuação calculada até o momento.
                    return False, pontuacao_total

    # Se o loop terminar sem atingir o limiar negativo, verifique o limiar positivo final.
    passou_no_filtro = pontuacao_total >= limiar_pontuacao_positivo
    
    return passou_no_filtro, pontuacao_total

############################################################################################## 

# --- 5. APLICAÇÃO DO FILTRO EM UMA NOVA AMOSTRA DO DIÁRIO OFICIAL ---
if True: 
    print("\n\n--- 5. Aplicação do Filtro em um Novo DataFrame ---")

    if df_regras_filtro.empty:
        print("ALERTA: Nenhuma regra de filtro carregada. Não é possível aplicar o filtro.")
    else:
        # --- A. CARREGUE SEU NOVO DATAFRAME DO DIÁRIO OFICIAL (BRUTO) AQUI ---
        # Substitua pelo carregamento do seu DataFrame real.
        # Exemplo:
        # caminho_novo_diario = input("Digite o caminho para o CSV da nova amostra do Diário Oficial (bruto): ")
        # try:
        #     df_nova_amostra_bruta = pd.read_csv(caminho_novo_diario)
        # except FileNotFoundError:
        #     print(f"Arquivo '{caminho_novo_diario}' não encontrado.")
            #     df_nova_amostra_bruta = pd.DataFrame()
            
            # Para demonstração, vamos criar um DataFrame de exemplo:
    
        df_nova_amostra_bruta = df_diario_completo
        # !!! AJUSTE O NOME DA COLUNA QUE CONTÉM O TEXTO PRINCIPAL DA DECISÃO !!!
        COLUNA_TEXTO_PRINCIPAL_NOVA_AMOSTRA = 'texto'
        # !!! AJUSTE O NOME DA COLUNA 'Veículo' E O VALOR A SER DESCARTADO !!!
        COLUNA_VEICULO = 'Veículo'
        VALOR_VEICULO_A_DESCARTAR = 'Servidores'
        # !!! AJUSTE O NOME DA COLUNA 'Órgão' E O VALOR PARA INCLUSÃO OBRIGATÓRIA !!!
        COLUNA_ORGAO_PARAMETRO = 'Órgão' # Renomeado para não confundir com nome de variável
        VALOR_ORGAO_INCLUSAO_OBRIGATORIA = ['Gabinete do Prefeito', 
                                            'Tribunal de Contas do Município',
                                            'Câmara Municipal de São Paulo']

        
        print(f"DataFrame de nova amostra (exemplo) carregado com {len(df_nova_amostra_bruta)} publicações.")
        # -------------------------------------------------------------------

        if not df_nova_amostra_bruta.empty and COLUNA_TEXTO_PRINCIPAL_NOVA_AMOSTRA in df_nova_amostra_bruta.columns:
            print(f"\nAplicando pré-filtros e filtro de pontuação à coluna '{COLUNA_TEXTO_PRINCIPAL_NOVA_AMOSTRA}'...")
            print(f"Usando Limiar de Pontuação: {LIMIAR_PONTUACAO_FILTRO}")

            # --- B. APLICAR NOVAS REGRAS DE FILTRAGEM ---

            # B.1. Descartar linhas com 'Veículo' == 'Servidores'
            df_apos_descarte_veiculo = df_nova_amostra_bruta.copy() # Começar com uma cópia
            if COLUNA_VEICULO in df_apos_descarte_veiculo.columns:
                total_antes_descarte = len(df_apos_descarte_veiculo)
                df_apos_descarte_veiculo = df_apos_descarte_veiculo[df_apos_descarte_veiculo[COLUNA_VEICULO] != VALOR_VEICULO_A_DESCARTAR]
                descartados_veiculo = total_antes_descarte - len(df_apos_descarte_veiculo)
                print(f"  {descartados_veiculo} publicações descartadas (Veículo='{VALOR_VEICULO_A_DESCARTAR}'). Restam: {len(df_apos_descarte_veiculo)}")
            else:
                print(f"  AVISO: Coluna '{COLUNA_VEICULO}' não encontrada. Nenhum descarte por veículo realizado.")

            # B.2. Separar linhas de 'Gabinete do Prefeito' para inclusão obrigatória
            df_inclusao_obrigatoria = pd.DataFrame()
            df_para_filtro_pontuacao = df_apos_descarte_veiculo.copy() # O que sobrou após descarte por veículo

            if COLUNA_ORGAO_PARAMETRO in df_apos_descarte_veiculo.columns:
                filtro_inclusao = df_apos_descarte_veiculo[COLUNA_ORGAO_PARAMETRO].isin(VALOR_ORGAO_INCLUSAO_OBRIGATORIA)
                df_inclusao_obrigatoria = df_apos_descarte_veiculo[filtro_inclusao].copy()
                # Adicionar colunas de pontuação e status para consistência, mesmo que não pontuadas
                df_inclusao_obrigatoria['passou_no_filtro'] = True
                df_inclusao_obrigatoria['pontuacao_obtida'] = float('inf') # ou um valor alto como 9999

                df_para_filtro_pontuacao = df_apos_descarte_veiculo[~filtro_inclusao].copy()
                nomes_orgaos = "', '".join(VALOR_ORGAO_INCLUSAO_OBRIGATORIA)
                print(f"   {len(df_inclusao_obrigatoria)} publicações dos órgãos '{nomes_orgaos}' separadas para inclusão obrigatória.")
            else:
                print(f"  AVISO: Coluna '{COLUNA_ORGAO_PARAMETRO}' não encontrada. Nenhuma inclusão obrigatória por órgão realizada.")


            # B.3. Aplicar filtro de pontuação ao restante
            df_resultados_pontuacao_temp = pd.DataFrame()
            if not df_para_filtro_pontuacao.empty:
                resultados_pontuacao = []
                erro_critico_encontrado = False
                for idx, row in df_para_filtro_pontuacao.iterrows():
                    try:
                        texto_original_pub = row[COLUNA_TEXTO_PRINCIPAL_NOVA_AMOSTRA]
                        passou, pontuacao = aplicar_filtro_e_pontuar(
                                texto_original_pub,
                                df_regras_filtro,
                                LIMIAR_PONTUACAO_FILTRO, # Passando o limiar positivo
                                LIMIAR_PONTUACAO_NEGATIVA, # Passando o novo limiar negativo
                                nlp_spacy,
                                stopwords_pt,
                                usar_spacy
                            )
                        resultados_pontuacao.append({'passou_no_filtro': passou, 'pontuacao_obtida': pontuacao})
                    except Exception as e_filtro:
                        print(f"  ERRO CRÍTICO no processamento da publicação {idx}: {e_filtro}")
                        print(f"  Texto problemático: {str(texto_original_pub)[:200]}...")
                        erro_critico_encontrado = True
                        # Adiciona resultado padrão para não quebrar o fluxo
                        resultados_pontuacao.append({'passou_no_filtro': False, 'pontuacao_obtida': 0.0})
                        
                if erro_critico_encontrado:
                    print("\n⚠️  ERRO CRÍTICO DETECTADO: Falha no processamento de textos.")
                    print("🚫 CANCELANDO ENVIO DE EMAILS para evitar resultados incorretos.")
                    deveria_enviar_email = False
                
                # Validar que o número de resultados corresponde ao número de linhas
                if resultados_pontuacao and len(resultados_pontuacao) == len(df_para_filtro_pontuacao):
                    df_resultados_pontuacao_temp = pd.DataFrame(resultados_pontuacao, index=df_para_filtro_pontuacao.index)
                    df_para_filtro_pontuacao = pd.concat([df_para_filtro_pontuacao, df_resultados_pontuacao_temp], axis=1)
                elif resultados_pontuacao:
                    print(f"  AVISO: Número de resultados ({len(resultados_pontuacao)}) não corresponde ao número de linhas ({len(df_para_filtro_pontuacao)}). Ignorando resultados parciais.")
                
                df_passaram_na_pontuacao = df_para_filtro_pontuacao[df_para_filtro_pontuacao['passou_no_filtro'] == True] if 'passou_no_filtro' in df_para_filtro_pontuacao.columns else pd.DataFrame()
                print(f"  {len(df_passaram_na_pontuacao)} publicações passaram no filtro de pontuação.")
            else:
                print("  Nenhuma publicação restante para aplicar o filtro de pontuação.")
                df_passaram_na_pontuacao = pd.DataFrame()


            # B.4. Combinar os resultados: inclusão obrigatória + os que passaram na pontuação
            # Certificar que as colunas 'passou_no_filtro' e 'pontuacao_obtida' existem em df_passaram_na_pontuacao
            # antes de tentar concatenar, para evitar erros se df_passaram_na_pontuacao estiver vazio sem essas colunas.
            if 'passou_no_filtro' not in df_passaram_na_pontuacao.columns and not df_passaram_na_pontuacao.empty:
                 # Se df_passaram_na_pontuacao não estiver vazio mas não tiver as colunas, algo deu errado antes.
                 # Para segurança, podemos adicionar colunas vazias ou com valores padrão se for o caso,
                 # mas o ideal é que elas já existam. No nosso fluxo, elas são criadas.
                 print("ALERTA: df_passaram_na_pontuacao não tem as colunas de filtro. Isso não deveria acontecer.")


            # Concatenar os DataFrames. Se um estiver vazio, o concat ainda funciona.
            df_file_final_para_gemini = pd.concat([df_inclusao_obrigatoria, df_passaram_na_pontuacao], ignore_index=True)
            
            # Remover duplicatas caso um item do Gabinete do Prefeito também passasse na pontuação e fosse processado duas vezes
            # (o fluxo atual evita isso, mas é uma boa prática se os fluxos fossem diferentes)
            # Se você tiver uma coluna de ID única, use-a: df_file_final_para_gemini.drop_duplicates(subset=['id_unico_da_publicacao'], keep='first', inplace=True)
            # Se não, e os textos são o identificador:
            if COLUNA_TEXTO_PRINCIPAL_NOVA_AMOSTRA in df_file_final_para_gemini.columns:
                 df_file_final_para_gemini.drop_duplicates(subset=[COLUNA_TEXTO_PRINCIPAL_NOVA_AMOSTRA], keep='first', inplace=True)


            print("\n--- Resultados Finais do Filtro na Nova Amostra ---")
            if not df_file_final_para_gemini.empty:
                print(f"Total de publicações selecionadas para o Gemini (filé final): {len(df_file_final_para_gemini)}")
                print("Exemplos de publicações selecionadas:")
                for _, row_selecionada in df_file_final_para_gemini.head().iterrows():
                    if row_selecionada.get(COLUNA_ORGAO_PARAMETRO) in VALOR_ORGAO_INCLUSAO_OBRIGATORIA:
                        tipo_selecao = "Obrigatória"
                    else:
                        tipo_selecao = "Pontuação"
                    pont_obtida = row_selecionada.get('pontuacao_obtida', 'N/A')
                    if isinstance(pont_obtida, float) and pont_obtida != float('inf'):
                        pont_formatada = f"{pont_obtida:.2f}"
                    else:
                        pont_formatada = str(pont_obtida)

                    print(f"  Seleção: {tipo_selecao}, Pontuação: {pont_formatada} - Texto: '{str(row_selecionada[COLUNA_TEXTO_PRINCIPAL_NOVA_AMOSTRA])[:100]}...'")

                    print("\n--- Preparando Texto Combinado para Gemini ---")
            if not df_file_final_para_gemini.empty:

                textos_gabinete_lista = []
                textos_outras_lista = []

                # Separar os textos com base na coluna do órgão
                print(f"  🔍 DEBUG - Órgãos obrigatórios configurados: {VALOR_ORGAO_INCLUSAO_OBRIGATORIA}")
                
                for index, row in df_file_final_para_gemini.iterrows():
                    texto_atual = str(row[COLUNA_TEXTO_PRINCIPAL_NOVA_AMOSTRA])
                    orgao_da_linha = row.get(COLUNA_ORGAO_PARAMETRO, 'Não identificado')
                    
                    # DEBUG: Mostra comparação
                    print(f"  🔍 Linha {index}: Órgão='{orgao_da_linha}' | É obrigatório? {orgao_da_linha in VALOR_ORGAO_INCLUSAO_OBRIGATORIA}")
                    
                    # Verifica se a coluna Órgão existe e se o valor corresponde
                    if COLUNA_ORGAO_PARAMETRO in row and row[COLUNA_ORGAO_PARAMETRO] in VALOR_ORGAO_INCLUSAO_OBRIGATORIA:
                        textos_gabinete_lista.append(texto_atual)
                        print(f"    ✅ Adicionado à lista GABINETE")
                    else:
                        # Todos os outros (que passaram na pontuação) vão para esta lista
                        textos_outras_lista.append(texto_atual)
                        print(f"    ✅ Adicionado à lista OUTRAS")
                
                print(f"\n  📊 TOTAL - Gabinete: {len(textos_gabinete_lista)} | Outras: {len(textos_outras_lista)}")

                # Montar a string final com os headers solicitados
                partes_do_contexto = []

                if textos_gabinete_lista:
                    partes_do_contexto.append("--- Textos Gabinete do Prefeito, Câmara Municipal e Tribunal de Contas do Município (Análise Obrigatória) ---")
                    # Numerar e adicionar cada texto do gabinete
                    for i, texto_gab in enumerate(textos_gabinete_lista):
                        partes_do_contexto.append(f"GABINETE {i+1}:\n{texto_gab}")
                    # Adiciona um separador visual no final da seção (opcional)
                    partes_do_contexto.append("--- Fim Textos Gabinete ---")

                if textos_outras_lista:
                    # Adiciona espaço extra se ambas as seções existirem
                    if textos_gabinete_lista:
                        partes_do_contexto.append("\n") # Adiciona uma linha extra de espaço

                    partes_do_contexto.append("--- Outras Decisões (Selecionadas pelo Filtro) ---")
                    # Numerar e adicionar cada uma das outras decisões
                    for i, texto_outras in enumerate(textos_outras_lista):
                        partes_do_contexto.append(f"OUTRAS {i+1}:\n{texto_outras}")
                     # Adiciona um separador visual no final da seção (opcional)
                    partes_do_contexto.append("--- Fim Outras Decisões ---")

                # Junta todas as partes em uma única string, separadas por duas quebras de linha
                contexto_final_formatado_para_gemini = "\n\n".join(partes_do_contexto)

                print("\n--- Contexto Formatado para Enviar ao Gemini (Prévia dos primeiros 2000 caracteres) ---")
                print(contexto_final_formatado_para_gemini[:2000] + ("..." if len(contexto_final_formatado_para_gemini) > 2000 else ""))
                print("--- Fim da Prévia ---")

                print(f"\nA variável 'contexto_final_formatado_para_gemini' está pronta.")
                print("Use esta variável no seu prompt para a chamada da API do Gemini.")

                
            else:
                print("DataFrame final 'df_file_final_para_gemini' está vazio. Nada a formatar para o Gemini.")        

        elif df_nova_amostra_bruta.empty:
            print("O DataFrame da nova amostra (bruto) está vazio.")
        else:
            print(f"Coluna '{COLUNA_TEXTO_PRINCIPAL_NOVA_AMOSTRA}' não encontrada no DataFrame da nova amostra (bruto).")
#############################################################################################################################

        # === PASSO 6: CHAMAR GEMINI E ENVIAR RESULTADO POR E-MAIL ===

print("\n--- 6. Chamando Gemini e Enviando Resultado por E-mail ---")



# Prompt Template (com instruções sobre headers obrigatórios)
# (Usando o mesmo que definimos antes)
PROMPT_FINAL_PAUTAS = """
Você é um assessor de imprensa sênior e altamente seletivo da Prefeitura de São Paulo. Um puta de um jornalista foda. Sua especialidade é identificar no Diário Oficial de São Paulo assuntos de ALTO IMPACTO, com potencial de grande repercussão (negativa ou positiva) para a imagem da gestão municipal e decisões que revelem aspectos SIGNIFICATIVOS da gestão municipal para os cidadãos. Você tem um olhar crítico e descarta rapidamente o que é apenas burocracia ou de interesse restrito.

Sua resposta DEVE ser o relatório em si. Comece DIRETAMENTE com o "Resumo Executivo". NÃO inclua saudações, preâmbulos ou qualquer texto de caráter conversacional como "Ok, vamos ao que interessa." ou "Aqui está o seu relatório.". A sua resposta será enviada diretamente por e-mail, sem edições.

ESTRUTURA DA RESPOSTA:

PARTE 1: RESUMO EXECUTIVO
A partir dos textos que tiverem com o header "Textos Gabinete do Prefeito, Câmara Municipal e Tribunal de Contas do Município (Análise Obrigatória)", sua primeira função é preparar o Resumo Executivo, focando APENAS nas decisões do Gabinete do Prefeito.

Use a formatação Markdown para os títulos: um cabeçalho de nível 2 (##) para "Resumo Executivo" e um de nível 3 (###) para "GABINETE DO PREFEITO".

Destaque as principais decisões internas (aberturas de créditos suplementares, nomeações de alto escalão, sanções/vetos de leis, reestruturações) que a equipe precisa estar ciente. O objetivo aqui é o conhecimento estratégico e a prevenção de crises. Seja direto e objetivo.

NÃO DÊ SUGESTÕES DE PRÓXIMOS PASSOS PARA A SECRETARIA. NÃO COLOQUE COMO FONTE "GABINETE 6", POR EXEMPLO, isso é o seu índice interno.

PARTE 2: PAUTAS POSITIVAS
Para os textos com o header "Outras Decisões (Selecionadas pelo Filtro)", sua missão é identificar NO MÁXIMO 10 pautas, que devem:
    a. Mostrar APENAS aspectos positivos e concretos do trabalho da gestão.
    b. Ter potencial para virar notícia de impacto em grandes veículos de imprensa.
    c. Serem interessantes para um público amplo ou atender a critérios de noticiabilidade.

Use um cabeçalho de nível 2 em Markdown para o intertítulo desta seção: ## Pautas Positivas.

Gere a lista de pautas positivas como uma lista numerada. Para CADA PAUTA selecionada, o formato OBRIGATÓRIO é:

A linha do título deve começar com o número do item, seguido por um ponto e o título em negrito.

Abaixo do título, inclua DOIS tópicos (bullet points, usando '*'):

O primeiro tópico deve conter a explicação curta e precisa, sem prefixo.

O segundo tópico deve começar com "Fonte:" seguido da informação.

Exemplo de formatação para uma pauta:

[TÍTULO DA PRIMEIRA PAUTA EM NEGRITO]

[Explicação curta e precisa da pauta.]

Fonte: [Número do processo, portaria, etc.]

Critérios para PRIORIZAR pautas (busque por excelência e impacto):

NOVIDADE E RELEVÂNCIA ESTRATÉGICA: Lançamento de novos programas públicos transformadores, projetos inovadores com soluções criativas para problemas urbanos, ou investimentos substanciais em programas existentes de grande alcance.

GRANDE IMPACTO FINANCEIRO E SOCIAL EM PROJETOS ESTRUTURANTES: Editais de concorrência, licitações e contratos de cifras realmente elevadas (milhões de reais) destinados a projetos que mudam a paisagem da cidade ou a qualidade de vida de cidadãos (novas grandes escolas, hospitais de referência, obras de mobilidade urbana de grande porte, programas sociais de larga escala, soluções ambientais significativas).

MELHORIA SENSÍVEL EM SERVIÇOS PÚBLICOS ESSENCIAIS: Decisões que resultem em melhorias claras, perceptíveis e de grande escala em transporte, segurança pública, habitação/moradia, ou assistência social.

PLANEJAMENTO ESTRATÉGICO DE ALTO NÍVEL COM RESULTADOS VISÍVEIS A CAMINHO: Planos plurianuais, programas de metas ou resultados de consultas públicas que definam rumos importantes e com potencial de transformação para a cidade, especialmente se já houver marcos ou primeiros resultados a serem destacados.

IMPACTO EM ÁREAS EMBLEMÁTICAS OU PARA GRANDE NÚMERO DE PESSOAS: Ações em locais simbólicos, avenidas famosas e/ou monumentos  da cidade ou que afetem positivamente um número muito grande de munícipes.

PLANEJAMENTO ESTRATÉGICO DE ALTO NÍVEL COM RESULTADOS VISÍVEIS A CAMINHO: Criações de grupos de trabalho, atas de reunião com planejamentos e estudos de viabilidade.

Seja SELETIVO. Na dúvida, se não for claramente uma pauta de grande alcance e impacto positivo, NÃO inclua. Qualidade é mais importante que quantidade.

Critérios para ELIMINAR pautas (seja rigoroso):

Nomeações (exceto cargos de altíssimo escalão como Secretários), exonerações de baixo/médio escalão, aposentadorias, progressões de carreira, férias, licenças, homenagens, multas individuais, advertências, eventos internos ou de rotina administrativa.

Contratação de oficineiros para escolas.

Questões tributárias rotineiras, pequenas isenções ou imunidades que não representem uma mudança de política fiscal de grande impacto.

Aprovação de regimentos internos, criação de comissões internas com escopo limitado, credenciamentos rotineiros, atas de reuniões sem deliberações de grande impacto externo.

Contratos ou licitações de baixo valor, ou para aquisição de bens/serviços para manutenção burocrática (ex: compra de material de escritório, serviços de limpeza, manutenção predial, etc.).

Pequenas revitalizações de espaços públicos de impacto local muito restrito.

Concessão ou renovação de alvarás comerciais ou termos de permissão de uso rotineiros e individuais.

Qualquer item que seja apenas "business as usual", sem um claro gancho de novidade, relevância e impacto positivo para o cidadão em larga escala.

PARTE 3: RESUMO DO LEGISLATIVO E TRIBUNAL DE CONTAS DO MUNICÍPIO
Continue a análise dos textos com o header "Textos Gabinete do Prefeito, Câmara Municipal e Tribunal de Contas do Município (Análise Obrigatória)", focando agora no TCM e na Câmara Municipal.

Use um cabeçalho de nível 2 em Markdown para o intertítulo geral (## Resumo do Legislativo e Judiciário) e cabeçalhos de nível 3 para cada órgão (### TRIBUNAL DE CONTAS DO MUNICÍPIO e ### CÂMARA MUNICIPAL DE SÃO PAULO).

Para o Tribunal de Contas do Município:
Identifique Pontos de Atenção e Risco: suspensões de edital, apontamento de irregularidades, aplicação de multas a gestores, ou recomendações que critiquem um programa ou contrato da Prefeitura. Não me interessa saber nada que afeta o TCM, só o que afeta a Prefeitura.

Para a Câmara Municipal de São Paulo:
Monitore Ações de Fiscalização: Destaque a abertura de CPIs, convocações de secretários para prestar esclarecimentos ou requerimentos de informação que possam gerar desgaste político. Projetos de autoria do executivo também são interessantes.
Coloque aqui apenas Projetos de LEI que envolvam ou afetam DIRETAMENTE a Prefeitura de São Paulo. Não quero saber de projetos de lei com impacto difuso. NÃO DOU A MÍNIMA PARA SABER DE DISCURSOS EM QUE TIVERAM CRÍTICAS À PREFEITURA.
Algumas decisões de meses ou semanas anteriores à data atual podem aparecer entre as decisões da Câmara. Se atente a isso para não gerar alertas de coisas antigas.

SEJA CRITERIOSO.
--- OS TEXTOS DO DIÁRIO OFICIAL PARA ANÁLISE ESTÃO ABAIXO ---

{contexto_combinado}
""" 
###################################################################################################################################################

# --- Configuração do E-mail (MODIFICADO) ---
GMAIL_USER = os.getenv('GMAIL_USER') #"analise.prefsp@fsbcomunicacao.com.br"
GMAIL_APP_PASSWORD = os.getenv('GMAIL_APP_PASSWORD') # !! ATENÇÃO COM A SENHA NO CÓDIGO !!

# Lista de e-mails conforme destinatarios_automatizacoes.txt
_recipients_1 = os.getenv('AUTOMATION_RECIPIENTS_1', '')
LISTA_EMAILS_1 = [e.strip() for e in _recipients_1.split(',') if e.strip()] if _recipients_1 else [
    "prefsp@fsbcomunicacao.com.br",
    "brsouza@prefeitura.sp.gov.br",
    "acsouza@prefeitura.sp.gov.br", 
    "fbonadirman@prefeitura.sp.gov.br",
    "rui.lima@fsbholding.com.br",
    "analise.prefsp@fsbcomunicacao.com.br",
    "pedro.caramuru@setafsb.com.br"
]

# Lista de e-mails 2 (Manter conforme estava)
_recipients_2 = os.getenv('AUTOMATION_RECIPIENTS_2', '')
LISTA_EMAILS_2 = [e.strip() for e in _recipients_2.split(',') if e.strip()] if _recipients_2 else [
    "flaviofreire@PREFEITURA.SP.GOV.BR",
    "affonsoprado@PREFEITURA.SP.GOV.BR",
    "bastos.ro@gmail.com",
    "rodrigobastos@PREFEITURA.SP.GOV.BR",
    "npalma@PREFEITURA.SP.GOV.BR",
    "fabioportela@PREFEITURA.SP.GOV.BR",
]



# --- Bibliotecas necessárias ---
import markdown
from datetime import datetime

##############################################################################################################################################

# --- Sua função de envio de e-mail (MODIFICADA) ---
def send_email(subject, body, destinatarios):
    print("Entrega pelo painel de revisão. O executor legado não realiza disparos.")

# --- LÓGICA PRINCIPAL DESTE BLOCO ---

# Inicializar variável para evitar NameError
resposta_gemini_texto = "Nenhuma publicação relevante encontrada para análise hoje. Possíveis motivos: feriado, fim de semana, ou ausência de publicações que passaram pelos filtros de relevância."

# Verifica se a variável de contexto existe e não está vazia
if 'contexto_final_formatado_para_gemini' in locals() and isinstance(contexto_final_formatado_para_gemini, str) and contexto_final_formatado_para_gemini.strip():

    # Função para reduzir contexto quando tokens são excessivos - VERSÃO INTELIGENTE
    def reduzir_contexto_se_necessario(contexto, prompt_template, limite_tokens=None):
        """
        Reduz o contexto se a contagem de tokens for muito alta
        Usa estratégia adaptável baseada nos limits do Gemini API
        """
        modelo_temp = genai.GenerativeModel(MODELO_GEMINI)
        prompt_completo = prompt_template.format(contexto_combinado=contexto)
        
        try:
            contagem = modelo_temp.count_tokens(prompt_completo)
            tokens_atuais = contagem.total_tokens
            print(f"🔢 Contagem inicial de tokens: {tokens_atuais}")
            
            # Limite fixo em 900k tokens conforme capacidade da API disponível
            if limite_tokens is None:
                limite_tokens = 900000  # Manter capacidade máxima da API
                    
                print(f"📊 Limite definido: {limite_tokens:,} tokens (capacidade máxima da API)")
            
            if tokens_atuais <= limite_tokens:
                return contexto, tokens_atuais
                
            print(f"⚠️ Tokens excessivos ({tokens_atuais:,}). Reduzindo contexto com limite {limite_tokens:,}...")
            
            # Estratégia: manter textos obrigatórios e reduzir outros
            linhas = contexto.split('\n')
            linhas_obrigatorias = []
            linhas_outras = []
            
            in_obrigatorio = False
            for linha in linhas:
                if "Textos Gabinete do Prefeito, Câmara Municipal e Tribunal de Contas do Município (Análise Obrigatória)" in linha:
                    in_obrigatorio = True
                elif "Outras Decisões (Selecionadas pelo Filtro)" in linha:
                    in_obrigatorio = False
                
                if in_obrigatorio:
                    linhas_obrigatorias.append(linha)
                else:
                    linhas_outras.append(linha)
            
            # Reduzir progressivamente as "outras decisões" - PRESERVA MAIS CONTEÚDO
            reducao_percentual = 0.9  # Começar mantendo 90% (ao invés de 70%)
            while tokens_atuais > limite_tokens and reducao_percentual > 0.2:  # Parar em 20% (ao invés de 10%)
                tamanho_alvo = int(len(linhas_outras) * reducao_percentual)
                contexto_reduzido = '\\n'.join(linhas_obrigatorias + linhas_outras[:tamanho_alvo])
                
                prompt_teste = prompt_template.format(contexto_combinado=contexto_reduzido)
                contagem_teste = modelo_temp.count_tokens(prompt_teste)
                tokens_atuais = contagem_teste.total_tokens
                
                print(f"🔄 Testando com {reducao_percentual:.1%} do conteúdo: {tokens_atuais:,} tokens")
                
                if tokens_atuais <= limite_tokens:
                    aviso_reducao = f"\\n\\n📝 NOTA: Contexto otimizado para {reducao_percentual:.1%} ({tokens_atuais:,}/{limite_tokens:,} tokens). Análise completa dos textos obrigatórios mantida.\\n"
                    return contexto_reduzido + aviso_reducao, tokens_atuais
                
                reducao_percentual -= 0.1  # Redução gradual de 10%
            
            # Se ainda assim for muito grande, manter apenas obrigatórios
            contexto_minimo = '\\n'.join(linhas_obrigatorias)
            prompt_minimo = prompt_template.format(contexto_combinado=contexto_minimo)
            tokens_minimos = modelo_temp.count_tokens(prompt_minimo).total_tokens
            aviso_minimo = f"\\n\\n⚠️ NOTA IMPORTANTE: Apenas textos obrigatórios analisados ({tokens_minimos:,} tokens) para respeitar limites da API.\\n"
            return contexto_minimo + aviso_minimo, tokens_minimos
            
        except Exception as e:
            print(f"⚠️ Erro ao contar tokens: {e}. Usando contexto original.")
            return contexto, 0

    try:
        print("\n--- 6. Chamando Gemini e Enviando Resultado por E-mail ---")
        
        # Reduzir contexto se necessário antes de criar o prompt
        contexto_otimizado, tokens_finais = reduzir_contexto_se_necessario(
            contexto_final_formatado_para_gemini, 
            PROMPT_FINAL_PAUTAS
        )
        
        prompt_para_api = PROMPT_FINAL_PAUTAS.format(contexto_combinado=contexto_otimizado)

        resposta_gemini_texto = "ERRO: Análise do Gemini não foi executada ou falhou." # Valor padrão

        # Chama Gemini com sistema de retry
        def chamar_gemini_com_retry(prompt, max_tentativas=3):
            """
            Chama a API do Gemini com sistema de retry e tratamento específico para rate limiting
            """
            modelo = genai.GenerativeModel(MODELO_GEMINI)
            
            print(f"\nContando tokens para o modelo {MODELO_GEMINI}...")
            try:
                contagem_tokens = modelo.count_tokens(prompt)
                print(f"Total de tokens a serem enviados: {contagem_tokens.total_tokens}")
                
                # Aviso para contagem alta de tokens
                if contagem_tokens.total_tokens > 950000:
                    print(f"⚠️ AVISO: Contagem de tokens ({contagem_tokens.total_tokens}) está MUITO ALTA!")
            except Exception as e:
                print(f"⚠️ Não foi possível contar tokens: {e}")
            
            for tentativa in range(1, max_tentativas + 1):
                try:
                    print(f"\n🔄 Tentativa {tentativa}/{max_tentativas} - Enviando prompt ao modelo {MODELO_GEMINI}...")
                    resposta_gemini = modelo.generate_content(prompt)
                    
                    # Extração do texto da resposta
                    if hasattr(resposta_gemini, 'text'):
                        resposta_texto = resposta_gemini.text
                    elif hasattr(resposta_gemini, 'parts') and resposta_gemini.parts:
                        resposta_texto = "".join([part.text for part in resposta_gemini.parts if hasattr(part, 'text')])
                    else:
                        resposta_texto = f"ERRO: Formato de resposta inesperado.\n{resposta_gemini}"
                    
                    print("\n✅ --- Resposta do Gemini recebida (imprimindo prévia) ---")
                    print(resposta_texto[:1500] + ("..." if len(resposta_texto) > 1500 else ""))
                    print("--- Fim da prévia ---")

                    return aplicar_guardrails(resposta_texto)
                    
                except Exception as e:
                    erro_str = str(e)
                    print(f"❌ ERRO na tentativa {tentativa}: {erro_str}")
                    
                    # Tratamento específico para diferentes tipos de erro
                    if "429" in erro_str or "quota" in erro_str.lower() or "rate" in erro_str.lower():
                        if tentativa < max_tentativas:
                            delay = (2 ** tentativa) * 60  # Exponential backoff: 2, 4, 8 minutos
                            print(f"🕐 Rate limit atingido. Aguardando {delay} segundos antes da próxima tentativa...")
                            time.sleep(delay)
                            continue
                        else:
                            print("❌ Todas as tentativas falharam por quota/rate limit excedida.")
                            return f"QUOTA EXCEDIDA: O sistema do Gemini está temporariamente indisponível devido ao limite de uso. A publicação encontrada não pôde ser analisada. Verifique novamente mais tarde."
                            
                    elif "timeout" in erro_str.lower():
                        if tentativa < max_tentativas:
                            delay = 30 * tentativa  # 30, 60, 90 segundos para timeout
                            print(f"⏱️ Timeout detectado. Aguardando {delay} segundos...")
                            time.sleep(delay)
                            continue
                            
                    else:
                        # Outros erros: falha imediata
                        print(f"❌ Erro não relacionado a rate limiting: {erro_str}")
                        break
                        
            # Se chegou aqui, todas as tentativas falharam
            return f"ERRO PERSISTENTE NA CHAMADA DA API DO GEMINI: Todas as {max_tentativas} tentativas falharam. Último erro: {erro_str}"

        # Executar chamada com retry
        try:
            resposta_gemini_texto = chamar_gemini_com_retry(prompt_para_api)
        except Exception as e:
            print(f"❌ ERRO CRÍTICO na execução da função: {str(e)}")
            resposta_gemini_texto = f"ERRO CRÍTICO NA CHAMADA DA API DO GEMINI: {str(e)}"
            import traceback
            print("Stack trace completo:")
            print(traceback.format_exc())
            
    except Exception as e_geral:
        print(f"❌ ERRO GERAL no processamento do Gemini: {str(e_geral)}")
        resposta_gemini_texto = f"ERRO GERAL: {str(e_geral)}"
        import traceback
        print("Stack trace do erro geral:")
        print(traceback.format_exc())

else:
    print("\n⚠️ Nenhum contexto válido encontrado para enviar ao Gemini.")
    resposta_gemini_texto = "Nenhuma publicação relevante encontrada para análise hoje."



# Verificar se deve enviar e-mail
print("\n--- Verificando se há conteúdo relevante ---")

# REGRA ABSOLUTA: NENHUM EMAIL EM CASO DE ERRO
deveria_enviar_email = False

# Primeiro verifica se o DataFrame final tinha conteúdo
if 'df_file_final_para_gemini' in locals() and not df_file_final_para_gemini.empty:
    # RIGOROSO: SÓ ENVIA se teve SUCESSO COMPLETO no Gemini
    if ('contexto_final_formatado_para_gemini' in locals() and 
        isinstance(contexto_final_formatado_para_gemini, str) and 
        contexto_final_formatado_para_gemini.strip()):
        
        # VERIFICAÇÃO RIGOROSA: NÃO pode ter NENHUM indicador de erro
        if (resposta_gemini_texto and 
            len(resposta_gemini_texto.strip()) > 50 and
            "QUOTA EXCEDIDA" not in resposta_gemini_texto and
            "ERRO" not in resposta_gemini_texto and 
            "FALHA" not in resposta_gemini_texto and
            "falhou" not in resposta_gemini_texto and
            "PERSISTENTE" not in resposta_gemini_texto and
            "CRÍTICO" not in resposta_gemini_texto and
            "429" not in resposta_gemini_texto and
            "indisponível" not in resposta_gemini_texto and
            "timeout" not in resposta_gemini_texto.lower() and
            "exceeded" not in resposta_gemini_texto.lower()):
            deveria_enviar_email = True
            print("✅ TODOS OS CRITÉRIOS ATENDIDOS - Email será enviado")
        else:
            print("❌ ERRO DETECTADO na resposta - Email NÃO será enviado")
            print(f"    Resposta contém indicadores de erro: {resposta_gemini_texto[:100]}...")
            # deveria_enviar_email permanece False
        
if not deveria_enviar_email:
    print("❌ ENVIO DE EMAIL CANCELADO - NENHUM EMAIL SERÁ ENVIADO")
    if 'df_file_final_para_gemini' not in locals() or df_file_final_para_gemini.empty:
        print("  • Nenhuma publicação passou nos filtros de relevância")
        print("  • DataFrame final está vazio")
    elif "QUOTA EXCEDIDA" in resposta_gemini_texto or "429" in resposta_gemini_texto:
        print("  • QUOTA DO GEMINI EXCEDIDA - Não enviando email com erro")
        print("  • Sistema funcionou corretamente mas API está indisponível")
    elif any(erro in resposta_gemini_texto for erro in ["ERRO CRÍTICO", "ERRO PERSISTENTE", "ERRO GERAL", "FALHA"]):
        print("  • Erro crítico no processamento do Gemini")
    elif len(resposta_gemini_texto.strip()) <= 50:
        print("  • Resposta muito curta do Gemini")
    else:
        print("  • Resposta contém indicadores de erro ou falha")
    print(f"  • Conteúdo da resposta: {resposta_gemini_texto[:150]}...")
    print("  • REGRA ABSOLUTA: Nenhum email é enviado em caso de qualquer erro")
    
if deveria_enviar_email:
    # Enviar resultado por e-mail
    print("\n--- Preparando e-mails para envio ---")
    data_hoje = datetime.now().strftime("%d/%m/%Y")
    assunto_email = f"Análise de Pautas do Diário Oficial da Prefeitura de São Paulo - {data_hoje}"

    # Prepara corpo do e-mail em Markdown (uma única vez)
    corpo_email = f"# Análise de Pautas do Diário Oficial ({data_hoje})\n\n"
    #corpo_email += f"Resultado da análise do Gemini para os textos selecionados (filtrados por pontuação e/ou obrigatórios):\n\n"
    corpo_email += "---\n\n"
    corpo_email += resposta_gemini_texto
    corpo_email += "\n\n---\n"
    corpo_email += f"\n*Este e-mail foi gerado automaticamente pelo Prompta, projeto que transforma as milhares de páginas do Diário Oficial de São Paulo em inteligência acionável.*\n"


    # --- Disparos separados ---

    # Disparo para a primeira lista de e-mails
    print("\nDisparando para a LISTA 1...")
    send_email(assunto_email, corpo_email, LISTA_EMAILS_1)

    # Disparo para a segunda lista de e-mails
    print("\nDisparando para a LISTA 2...")
    send_email(assunto_email, corpo_email, LISTA_EMAILS_2)
    
    print("✅ Emails enviados com sucesso!")
else:
    print("📧 Nenhum email foi enviado hoje - aguardando conteúdo relevante.")
   

# === FIM DO BLOCO DE CHAMADA GEMINI E ENVIO DE EMAIL ===
        
