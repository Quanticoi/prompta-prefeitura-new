# -*- coding: utf-8 -*-
import base64
import math
import os
import re
import sys
import time
import unicodedata
from datetime import datetime, timedelta
from pathlib import Path

import fitz  # PyMuPDF
from google import genai
import markdown
import nltk
import pandas as pd
import requests
import spacy
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright
from dotenv import load_dotenv

# Carrega variáveis de ambiente do arquivo .env
load_dotenv()

# Guardrails editoriais
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
from core.guardrails import aplicar_guardrails

# ==============================================================================
# BLOCO 0: CONFIGURAÇÕES GERAIS E INICIALIZAÇÃO
# ==============================================================================
# ==============================================================================
# BLOCO 0: CONFIGURAÇÕES GERAIS E INICIALIZAÇÃO
# ==============================================================================

print(f"--- Módulo de Análise do Diário Oficial do RJ ---")
print(f"Iniciado em: {pd.Timestamp.now(tz='America/Sao_Paulo').strftime('%Y-%m-%d %H:%M:%S %Z')}")

# --- CONFIGURAÇÕES DO SCRIPT ---
DOWNLOAD_DIR = Path("do_rj_pdfs")
SCRIPT_DIRECTORY = os.path.dirname(os.path.abspath(__file__))
NOME_ARQUIVO_REGRAS = os.path.join(SCRIPT_DIRECTORY, "regras_govrj.csv")
# Modelo Gemini
MODELO_GEMINI = 'gemini-2.5-flash'  # Modelo mais recente com maior capacidade

# --- CONFIGURAÇÃO DE SEGREDOS (LIDOS DO AMBIENTE) ---
# A chave GEMINI_API_KEY não é mais necessária
GMAIL_USER = os.getenv('GMAIL_USER')
GMAIL_APP_PASSWORD = os.getenv('GMAIL_APP_PASSWORD')
_recipients_1 = os.getenv('AUTOMATION_RECIPIENTS_1', '')
EMAIL_DESTINATARIOS = [e.strip() for e in _recipients_1.split(',') if e.strip()] if _recipients_1 else ["catalina.arica@fsbcomunicacao.com.br",
                      "flavia.duarte@fsbcomunicacao.com.br",
                      "joao.vitor@fsbcomunicacao.com.br",
                      "andre.nunes@fsbcomunicacao.com.br",
                      "vital.neto@fsbcomunicacao.com.br",
                      "rui.lima@fsbholding.com.br",
                      "karina.ferreira@fsbcomunicacao.com.br",
                      "pedro.caramuru@setafsb.com.br"]

# --- VERIFICAÇÃO DE SEGREDOS ---
if not all([GMAIL_USER, GMAIL_APP_PASSWORD, EMAIL_DESTINATARIOS]):
    print("ERRO CRÍTICO: Variáveis de ambiente/segredos não configuradas (GMAIL_USER, GMAIL_APP_PASSWORD).")
    sys.exit("Encerrando devido a segredos ausentes.")

# --- CONFIGURAÇÕES DE LIMITE DE TOKENS ---
MAX_INPUT_TOKENS = 1000000  # Limite muito conservador (50% do limite de 2M tokens/min)
TOKENS_PER_CHAR_ESTIMATE = 0.25  # Estimativa: ~4 caracteres por token
MAX_RETRY_ATTEMPTS = 5  # Aumentado para 5 tentativas
BASE_RETRY_DELAY = 90   # Aumentado para 90 segundos
SERVER_OVERLOAD_DELAY = 180  # 3 minutos para erro 503

def estimar_tokens(texto):
    """Estima o número de tokens baseado no número de caracteres."""
    return int(len(texto) * TOKENS_PER_CHAR_ESTIMATE)

def truncar_contexto_se_necessario(contexto, max_tokens):
    """Trunca o contexto se exceder o limite de tokens."""
    tokens_estimados = estimar_tokens(contexto)
    if tokens_estimados <= max_tokens:
        return contexto, tokens_estimados
    
    # Calcula quantos caracteres manter (com margem de segurança)
    chars_para_manter = int((max_tokens * 0.9) / TOKENS_PER_CHAR_ESTIMATE)
    contexto_truncado = contexto[:chars_para_manter]
    
    # Adiciona aviso sobre truncamento
    aviso_truncamento = "\n\n[AVISO: Contexto truncado devido ao limite de tokens da API]"
    contexto_final = contexto_truncado + aviso_truncamento
    
    return contexto_final, estimar_tokens(contexto_final)

# --- CONFIGURAÇÃO DA API DO GEMINI ---
print("\n--- Configurando API do Gemini ---")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

if not GEMINI_API_KEY:
    print("ERRO CRÍTICO: A variável de ambiente GEMINI_API_KEY não foi encontrada ou está vazia.")
    sys.exit("Encerrando: Chave de API ausente.")
else:
    print(f"API Key encontrada. Comprimento: {len(GEMINI_API_KEY)} caracteres.")
    print(f"Verificação da chave: Inicia com '{GEMINI_API_KEY[:4]}' e termina com '{GEMINI_API_KEY[-4:]}'.")
    try:
        # Configuração para nova biblioteca google.genai
        client = genai.Client(api_key=GEMINI_API_KEY)
        print("API Key do Gemini configurada com sucesso na nova biblioteca google.genai.")
        print(f"Modelo a ser usado: {MODELO_GEMINI}")
    except Exception as e_apikey:
        print(f"ERRO ao configurar API Key do Gemini: {e_apikey}")
        sys.exit("Encerrando: Falha na configuração da API.")

# ==============================================================================
# BLOCO 1: RASPAGEM E DOWNLOAD DO PDF COM PLAYWRIGHT
# ==============================================================================

def baixar_pdf_com_requests(pdf_url: str, caminho_arquivo: Path, context) -> bool:
    """Baixa o PDF em streaming usando os cookies obtidos pelo Playwright."""
    session = requests.Session()
    for cookie in context.cookies(pdf_url):
        session.cookies.set(
            cookie["name"],
            cookie["value"],
            domain=cookie.get("domain"),
            path=cookie.get("path", "/"),
        )

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        ),
        "Accept": "application/pdf,text/html;q=0.9,*/*;q=0.8",
        "Referer": "https://www.ioerj.com.br/portal/modules/conteudoonline/",
    }

    try:
        with session.get(pdf_url, headers=headers, stream=True, timeout=(30, 300)) as resp:
            print(f"Status do download do PDF: {resp.status_code}")
            print(f"Content-Type do download: {resp.headers.get('content-type', '')}")
            resp.raise_for_status()

            first_chunk = True
            with caminho_arquivo.open("wb") as file_obj:
                for chunk in resp.iter_content(chunk_size=1024 * 256):
                    if not chunk:
                        continue
                    if first_chunk and not chunk.lstrip().startswith(b"%PDF"):
                        print("Falha: resposta recebida nao parece ser um PDF.")
                        return False
                    first_chunk = False
                    file_obj.write(chunk)

        if caminho_arquivo.stat().st_size == 0:
            print("Falha: PDF baixado com tamanho zero.")
            return False
        return True
    except Exception as exc:
        print(f"Falha no download em streaming do PDF: {exc}")
        return False

def salvar_pdf_de_response(response, caminho_arquivo: Path) -> bool:
    """Salva o PDF diretamente da resposta carregada pelo Chromium."""
    if not response:
        return False

    content_type = (response.headers.get("content-type") or "").lower()
    if "pdf" not in content_type:
        return False

    try:
        body = response.body()
        if not body or not body.lstrip().startswith(b"%PDF"):
            print("Resposta do Chromium tem content-type PDF, mas corpo invalido.")
            return False
        caminho_arquivo.write_bytes(body)
        print(f"PDF salvo a partir da resposta do Chromium ({len(body)} bytes).")
        return True
    except Exception as exc:
        print(f"Falha ao salvar PDF da resposta do Chromium: {exc}")
        return False

def baixar_diario_playwright() -> Path | None:
    """
    Baixa o Diário Oficial do RJ (Parte I) para a data atual.
    Retorna o caminho do arquivo baixado em caso de sucesso, ou None em caso de falha.
    """
    DOWNLOAD_DIR.mkdir(exist_ok=True)
    hoje_str = datetime.now().strftime('%Y%m%d')
    hoje_base64 = base64.b64encode(hoje_str.encode('utf-8')).decode('utf-8')
    SELECAO_URL = f"https://www.ioerj.com.br/portal/modules/conteudoonline/do_seleciona_edicao.php?data={hoje_base64}"
    print(f"Acessando URL para a data de hoje ({hoje_str}): {SELECAO_URL}")

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(
                headless=True,
                args=[
                    '--no-sandbox',
                    '--disable-dev-shm-usage',
                    '--disable-blink-features=AutomationControlled',
                    '--disable-web-security'
                ]
            )
            context = browser.new_context(
                accept_downloads=True,
                user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
                viewport={'width': 1920, 'height': 1080},
                extra_http_headers={
                    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
                    'Accept-Language': 'pt-BR,pt;q=0.9,en;q=0.8',
                    'Accept-Encoding': 'gzip, deflate, br',
                    'DNT': '1',
                    'Connection': 'keep-alive',
                    'Upgrade-Insecure-Requests': '1',
                }
            )
            page = context.new_page()
            # Aumenta tolerância de tempo para GitHub Actions (ambientes mais lentos)
            page.set_default_navigation_timeout(180000)  # 3 minutos
            page.set_default_timeout(180000)  # 3 minutos
            
            # Tenta acessar com retry em caso de timeout
            max_retries = 3
            for tentativa in range(max_retries):
                try:
                    print(f"Tentativa {tentativa + 1}/{max_retries} de acessar o site...")
                    # Tenta primeiro a data de hoje
                    page.goto(SELECAO_URL, wait_until="domcontentloaded", timeout=180000)
                    print("✅ Acesso bem-sucedido!")
                    break
                except Exception as e:
                    print(f"Erro na tentativa {tentativa + 1}: {str(e)[:100]}")
                    
                    # Na última tentativa, tenta a data de ontem como fallback
                    if tentativa == max_retries - 1:
                        print("Tentando data de ontem como fallback...")
                        ontem = datetime.now() - timedelta(days=1)
                        ontem_str = ontem.strftime('%Y%m%d')
                        ontem_base64 = base64.b64encode(ontem_str.encode('utf-8')).decode('utf-8')
                        SELECAO_URL_ONTEM = f"https://www.ioerj.com.br/portal/modules/conteudoonline/do_seleciona_edicao.php?data={ontem_base64}"
                        try:
                            page.goto(SELECAO_URL_ONTEM, wait_until="domcontentloaded", timeout=180000)
                            print(f"✅ Acesso bem-sucedido com data de ontem ({ontem_str})!")
                            break
                        except:
                            print("Todas as tentativas de acesso falharam (hoje e ontem).")
                            browser.close()
                            return None
                    else:
                        print(f"Aguardando 15 segundos antes da próxima tentativa...")
                        time.sleep(15)

            anchor = page.query_selector("a:has-text('Parte I (Poder Executivo)')")
            if not anchor:
                print(f"Link 'Parte I' não encontrado para a data {hoje_str}. O diário pode não ter sido publicado.")
                browser.close()
                return None

            href = anchor.get_attribute("href")
            mostra_url = page.evaluate("u => new URL(u, location.href).href", href)

            pdf_url = None
            pdf_response = None
            def handle_response(resp):
                nonlocal pdf_url, pdf_response
                if "pdf" in resp.headers.get("content-type", "").lower():
                    pdf_url = resp.url
                    pdf_response = resp

            page.on("response", handle_response)
            # Navega para a página da edição usando um wait mais permissivo
            navigation_response = page.goto(mostra_url, wait_until="domcontentloaded")
            # Tenta aguardar algum elemento típico de viewer
            try:
                page.wait_for_selector('iframe, embed, object, a[href$=".pdf"]', timeout=30000)
            except Exception:
                pass

            # Tentativa ativa de capturar a resposta do PDF por evento
            if not pdf_url:
                try:
                    resp_event = page.wait_for_event(
                        'response',
                        timeout=30000,
                        predicate=lambda r: 'pdf' in (r.headers.get('content-type') or '').lower()
                    )
                    pdf_url = resp_event.url
                    pdf_response = resp_event
                except Exception:
                    pdf_url = None

            if not pdf_url:
                print("Não foi possível interceptar a URL do PDF. Tentando buscar em elementos da página.")
                candidates = page.query_selector_all('iframe[src], embed[src], object[data], a[href$=".pdf"]')
                for el in candidates:
                    raw = el.get_attribute("src") or el.get_attribute("data") or el.get_attribute("href")
                    if raw and '.pdf' in raw:
                        pdf_url = page.evaluate("u => new URL(u, location.href).href", raw)
                        break
            
            if not pdf_url:
                print("Falha: não encontrei a URL final do PDF.")
                browser.close()
                return None

            print("URL do PDF encontrada:", pdf_url)
            nome_arquivo = f"diario_rj_{hoje_str}_parte_I.pdf"
            caminho_arquivo = DOWNLOAD_DIR / nome_arquivo

            if (
                not salvar_pdf_de_response(pdf_response, caminho_arquivo)
                and not salvar_pdf_de_response(navigation_response, caminho_arquivo)
                and not baixar_pdf_com_requests(pdf_url, caminho_arquivo, context)
            ):
                browser.close()
                return None

            print("PDF salvo em:", caminho_arquivo)
            browser.close()
            return caminho_arquivo
    except Exception as e:
        print(f"Ocorreu um erro durante a raspagem com Playwright: {e}")
        return None

# ==============================================================================
# BLOCO 2: EXTRAÇÃO E TABULAÇÃO DE DADOS DO PDF
# ==============================================================================

def extrair_texto_pdf_rj(pdf_path: Path) -> str:
    """Extrai o texto formatado de um PDF."""
    try:
        doc = fitz.open(pdf_path)
        def int_to_rgb(c): r, g, b = (c >> 16) & 255, (c >> 8) & 255, c & 255; return f"rgb({r},{g},{b})"
        text_lines = []
        for page in doc:
            blocks = page.get_text("dict")["blocks"]
            for b in blocks:
                if "lines" in b:
                    for l in b["lines"]:
                        for s in l["spans"]:
                            fnt = s["font"]
                            tag = (f'<span font="{s["font"]}" size="{s["size"]}" color="{int_to_rgb(s["color"])}" '
                                   f'bold="{"Bold" in fnt}">{s["text"]}</span>')
                            text_lines.append(tag)
        return "\n".join(text_lines)
    except Exception as e:
        print(f"Ocorreu um erro ao ler o PDF '{pdf_path}': {e}")
        return ""

from parser_atos import tabular_dados_rj
# ==============================================================================
# BLOCO 3: ANÁLISE COM IA E ENVIO DE E-MAIL
# ==============================================================================

def analisar_e_enviar_email_rj(df_diario_completo):
    """Aplica as regras de negócio, chama a IA e envia o e-mail com o relatório."""
    if df_diario_completo.empty:
        print("DataFrame vazio, não há o que analisar.")
        return

    # --- 1. CONFIGURAÇÃO NLP ---
    try:
        nltk.download('punkt', quiet=True); nltk.download('stopwords', quiet=True)
        nlp_spacy = spacy.load('pt_core_news_sm')
        usar_spacy = True
    except OSError:
        nlp_spacy = None; usar_spacy = False
        print("ALERTA: spaCy não encontrado. Usando NLTK.")
    
    stopwords_pt = nltk.corpus.stopwords.words('portuguese')
    stopwords_pt.extend(['nº','secretaria','sei','processo','despacho','portaria','resolução','decreto'])
    
    def preprocessar_texto_para_filtro(texto, nlp, stopwords, use_spacy):
        if not isinstance(texto, str): return []
        texto = re.sub(r'[^\w\s]', ' ', texto.lower())
        texto = re.sub(r'\s+', ' ', re.sub(r'\d+', ' ', texto)).strip()
        if use_spacy and nlp:
            return [t.lemma_ for t in nlp(texto) if not t.is_stop and t.lemma_ not in stopwords]
        else:
            stemmer = nltk.stem.RSLPStemmer()
            return [stemmer.stem(t) for t in nltk.word_tokenize(texto) if t not in stopwords]

    # --- 2. CARREGAMENTO DE REGRAS ---
    try:
        df_regras = pd.read_csv(NOME_ARQUIVO_REGRAS, sep=';', encoding='latin1')
        df_regras.dropna(subset=['Termo', 'Forca', 'Categoria'], inplace=True)
        df_regras['Termo'] = df_regras['Termo'].astype(str).str.lower().str.strip()
        df_regras['Categoria'] = df_regras['Categoria'].astype(str).str.lower().str.strip()
        df_regras_crise = df_regras[df_regras['Categoria'] == 'crise'].copy()
        df_regras_propositivas = df_regras[df_regras['Categoria'] == 'propositiva'].copy()
        df_regras_descarte = df_regras[df_regras['Forca'] < 0].copy()
    except Exception as e:
        print(f"ERRO CRÍTICO ao carregar regras: {e}"); return

    # --- 3. APLICAÇÃO DO FILTRO ---
    def aplicar_filtro(texto):
        tokens = preprocessar_texto_para_filtro(texto, nlp_spacy, stopwords_pt, usar_spacy)
        texto_str = " ".join(tokens)
        def _calc_score(df_r):
            score = 0
            for _, r in df_r.iterrows():
                termo = str(r['Termo'])
                if (' ' in termo and termo in texto_str) or (' ' not in termo and termo in tokens):
                    score += float(r['Forca'])
            return score
        if _calc_score(df_regras_descarte) <= -10.0: return False
        return (_calc_score(df_regras_crise) >= 15.0) or (_calc_score(df_regras_propositivas) >= 20.0)

    df_diario_completo['Texto_Completo'] = df_diario_completo['Nome_decisao'] + " " + df_diario_completo['Texto']
    
    ORGAOS_OBRIGATORIOS = ["ATOS DO PODER EXECUTIVO", "ATOS DO GOVERNADOR", "ATOS DO PODER LEGISLATIVO"]
    df_obrigatorios = df_diario_completo[df_diario_completo['Órgão'].isin(ORGAOS_OBRIGATORIOS)].copy()
    df_para_filtrar = df_diario_completo[~df_diario_completo['Órgão'].isin(ORGAOS_OBRIGATORIOS)].copy()
    
    df_passaram_filtro = df_para_filtrar[df_para_filtrar['Texto_Completo'].apply(aplicar_filtro)].copy()
    
    df_obrigatorios['tipo_selecao'] = 'Obrigatória'
    df_passaram_filtro['tipo_selecao'] = 'Pontuação'
    
    df_final_gemini = pd.concat([df_obrigatorios, df_passaram_filtro], ignore_index=True).drop_duplicates(subset=['Texto_Completo'])
    
    if df_final_gemini.empty:
        print("Nenhuma pauta selecionada para análise da IA."); return

    # --- 4. PREPARAÇÃO DO CONTEXTO E CHAMADA DA IA ---
    partes_contexto = []
    textos_obrigatorios = df_final_gemini[df_final_gemini['tipo_selecao'] == 'Obrigatória']['Texto_Completo'].tolist()
    textos_filtrados = df_final_gemini[df_final_gemini['tipo_selecao'] == 'Pontuação']['Texto_Completo'].tolist()

    if textos_obrigatorios:
        partes_contexto.append("--- Textos de Órgãos de Análise Obrigatória ---")
        partes_contexto.extend(f"OBRIGATÓRIO {i+1}:\n{t}" for i, t in enumerate(textos_obrigatorios))
    if textos_filtrados:
        partes_contexto.append("\n--- Outras Decisões (Selecionadas pelo Filtro de Relevância) ---")
        partes_contexto.extend(f"FILTRADO {i+1}:\n{t}" for i, t in enumerate(textos_filtrados))
        
    contexto_pronto_para_api = unicodedata.normalize('NFKD', "\n\n".join(partes_contexto)).encode('ascii', 'ignore').decode('utf-8')
    
    # --- VERIFICAÇÃO E LIMITAÇÃO DE TOKENS ---
    contexto_limitado, tokens_estimados = truncar_contexto_se_necessario(contexto_pronto_para_api, MAX_INPUT_TOKENS)
    print(f"📊 Tokens estimados no contexto: {tokens_estimados:,}")
    
    if tokens_estimados != estimar_tokens(contexto_pronto_para_api):
        print("⚠️  Contexto foi truncado devido ao limite de tokens")

    PROMPT_FINAL_PAUTAS = """
    Você é um jornalista e editor-chefe da Secretaria de Comunicação Social do governo estadual do Rio de Janeiro. Sua missão é analisar as publicações do Diário Oficial do estado abaixo para identificar pautas de alto impacto, tanto positivas quanto negativas.
    
    Sua análise deve ser dividida em três seções claras:
    
    **RESUMO EXECUTIVO**
    (Baseado nos textos de "Análise Obrigatória")
    - Resuma as decisões mais importantes do Governador do Estado, do Poder Executivo e Legislativo. O foco é o conhecimento estratégico interno da equipe de comunicação. Seja direto e objetivo.
    
    **PONTOS SENSÍVEIS**
    (Baseado em TODOS os textos)
    - Identifique ATÉ 3 atos com claro potencial de repercussão negativa (aumento de impostos, cortes de orçamento, decisões judiciais adversas, etc.). Para cada um:
      - **Título jornalístico da decisão**
      - **Fonte:** (Portaria, Decreto, etc.)
      - Explique o que o ato prevê e a sensibilidade do tema sob o ponto de vista de comunicação.
    
    **3. PAUTAS POSITIVAS DE ALTO IMPACTO**
    (Baseado em TODOS os textos)
    - Identifique ATÉ 10 pautas que mostrem ações positivas e concretas da gestão (criação de programas, inaugurações, investimentos, desburocratização, etc.). Para cada uma:
      - **Título jornalístico da decisão**.
      - **Fonte:** (Portaria, Decreto, etc.)
      - O que a decisão prevê e qual seu impacto positivo.
    
    IMPORTANTE: A SUA RESPOSTA VAI SER DIRETAMENTE ENVIADA POR E-MAIL, ENTÃO NÃO USE SAUDAÇÕES OU DESPEDIDAS.

    --- TEXTOS DO DIÁRIO OFICIAL PARA ANÁLISE ---
    
    {contexto_combinado}
    """
    prompt_para_api = PROMPT_FINAL_PAUTAS.format(contexto_combinado=contexto_limitado)

    # --- 4.1. PAUSA PREVENTIVA E CHAMADA DA API COM RETRY INTELIGENTE ---
    print("⏸️  Aguardando 60 segundos para evitar conflitos de quota...")
    time.sleep(60)  # Pausa preventiva aumentada
    
    resposta_texto = None
    modelo_atual = MODELO_GEMINI
    
    for tentativa in range(MAX_RETRY_ATTEMPTS):
        try:
            print(f"🤖 Tentativa {tentativa + 1}/{MAX_RETRY_ATTEMPTS} - Chamando API do Gemini (modelo: {modelo_atual})...")
            
            resposta = client.models.generate_content(
                model=modelo_atual,
                contents=prompt_para_api
            )
            resposta_texto = aplicar_guardrails(resposta.text)
            print(f"✅ Análise da IA concluída com sucesso usando {modelo_atual}")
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
                    
                    
                    print(f"⏱️  Servidor sobrecarregado. Aguardando {delay} segundos antes da próxima tentativa...")
                    time.sleep(delay)
                    continue
                    
            # Erro 429 - Rate limit / quota
            elif "429" in erro_str or "quota" in erro_str.lower() or "rate" in erro_str.lower():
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
            
            # Se chegou aqui e é a última tentativa, relança a exceção
            if tentativa == MAX_RETRY_ATTEMPTS - 1:
                print("❌ Todas as tentativas falharam. Encerrando sem enviar e-mail.")
                raise e
    
    if resposta_texto is None:
        raise Exception("Falha em todas as tentativas de chamada da API")
    
    print("Entrega pelo painel de revisão. O executor legado não realiza disparos.")
        
# ==============================================================================
# BLOCO 4: ORQUESTRADOR PRINCIPAL
# ==============================================================================

def main():
    """Função principal que orquestra todo o processo para o RJ."""
    caminho_pdf = baixar_diario_playwright()
    
    if caminho_pdf:
        print("\n--- Download concluído. Iniciando extração de texto do PDF. ---")
        texto_extraido = extrair_texto_pdf_rj(caminho_pdf)
        
        if texto_extraido:
            print("\n--- Extração concluída. Iniciando tabulação dos dados. ---")
            df_final = tabular_dados_rj(texto_extraido)
            
            if not df_final.empty:
                print(f"\n--- Tabulação concluída. {len(df_final)} registros encontrados. ---")
                print("--- Iniciando análise com IA e envio de e-mail. ---")
                analisar_e_enviar_email_rj(df_final)
            else:
                print("\n--- Nenhum dado foi tabulado a partir do PDF. ---")
        else:
            print("\n--- Falha na extração de texto do PDF. ---")
    else:
        print("\n--- Falha no download do Diário Oficial do RJ. Processo encerrado. ---")
        sys.exit("Encerrando: download do Diario Oficial do RJ falhou.")

if __name__ == "__main__":
    main()
