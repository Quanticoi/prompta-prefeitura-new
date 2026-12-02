# -*- coding: utf-8 -*-
import os
import json
import re
import sys
import time
import threading
from pathlib import Path
import unicodedata
from datetime import datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from downloads import baixar_pdf, baixar_colecao
from execucao_lotes import iniciar_progresso, encerrar_progresso, progresso
from gemini_ssp import gerar_extenso

from regras_negocio import DESTINATARIOS, carregar_regras, selecionar_publicacao
from relatorio_ssp import (
    ErroRelatorio, caminho_origem, carregar_config,
    montar_boletim, registrar_candidatos, renderizar, validar_url,
)

from parser_doe import processar_pdf_para_tabela
import google.generativeai as genai
import pandas as pd
import pytz
import requests
from tqdm import tqdm


# ==============================================================================
# BLOCO 0: CONFIGURAÇÕES GERAIS E INICIALIZAÇÃO
# ==============================================================================

print(f"--- Módulo de Análise do Diário Oficial de SP | SSP-SP ---")
print(f"Iniciado em: {pd.Timestamp.now(tz='America/Sao_Paulo').strftime('%Y-%m-%d %H:%M:%S %Z')}")

# --- CONFIGURAÇÕES DO SCRIPT ---
PASTA_DOWNLOAD = os.getenv('SSP_DOWNLOAD_DIR', 'diarios_do_dia')
ARQUIVO_SAIDA_CSV = "diario_oficial_consolidado.csv"
# Downloads seriais: duas tentativas por rodada, até três rodadas dos pendentes.
MAX_RETRIES = 2
TIMEZONE_SP = pytz.timezone('America/Sao_Paulo')
# O arquivo de regras agora é lido da raiz do repositório
# --- ALTERAÇÃO AQUI ---
# Constrói o caminho para o arquivo de regras de forma relativa ao script,
# garantindo que funcione de dentro da nova pasta.
SCRIPT_DIRECTORY = os.path.dirname(os.path.abspath(__file__))
NOME_ARQUIVO_REGRAS = os.path.join(SCRIPT_DIRECTORY, "regras_ssp.csv")

# --- URLs da API ---
BASE_URL_JOURNALS = "https://do-api-web-search.doe.sp.gov.br/v2/journals"
BASE_URL_SECTIONS = "https://do-api-web-search.doe.sp.gov.br/v2/sections"
BASE_URL_PDF_URL = "https://do-api-publication-pdf.doe.sp.gov.br/v1/editions/url"
TARGET_SUFFIXES = (
    "_Executivo_Atos de Gestão e Despesas.pdf",
    "_Executivo_Atos de Pessoal.pdf",
    "_Executivo_Atos Normativos.pdf",
    "_Legislativo_Atos Legislativos e Parlamentares da Assembleia.pdf",
)

# --- CONFIGURAÇÃO DE SEGREDOS (LIDOS DO AMBIENTE) ---
# No GitHub Actions, estes valores virão dos "Secrets" do repositório
GEMINI_API_KEY = os.getenv('GEMINI_API_KEY')
GMAIL_USER = os.getenv('GMAIL_USER')
EMAIL_DESTINATARIOS = DESTINATARIOS.copy()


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
# Segmentação original preservada; proveniência adicional apenas em memória.

def sanitize_filename(name: str) -> str:
    return re.sub(r'[<>:"/\\|?*]', '_', name)

def consultar_api(url):
    response = session.get(url, timeout=90)
    response.raise_for_status()
    dados = response.json()
    if not isinstance(dados, dict):
        raise ErroRelatorio('Resposta inesperada da coleta')
    return dados


def consultar_url_edicao(journal, section, data_edicao, arquivo_alvo):
    """404 de seção não analisada não compromete a cobertura dos cadernos SSP."""
    contexto = f"{journal['name']} / {section['name']}"
    url = (f"{BASE_URL_PDF_URL}?JournalId={journal['id']}"
           f"&RootSectionId={section['id']}&EditionDate={data_edicao}")
    try:
        dados = consultar_api(url)
    except requests.exceptions.HTTPError as exc:
        if exc.response is not None and exc.response.status_code == 404 and not arquivo_alvo:
            print(f"      Seção fora dos cadernos SSP sem PDF nesta edição (HTTP 404): {contexto}")
            return None
        raise
    if not dados.get('url'):
        if arquivo_alvo:
            raise ErroRelatorio(f'Coleta incompleta: caderno SSP sem URL: {contexto}')
        print(f"      Seção fora dos cadernos SSP sem URL nesta edição: {contexto}")
        return None
    return dados['url']


def download_pdf(download_url: str, file_path: str) -> str:
    return baixar_pdf(download_url, file_path, tentativas=MAX_RETRIES)

def processar_e_concatenar_pdfs(lista_pdf_paths: list) -> pd.DataFrame:
    dfs = [processar_pdf_para_tabela(path) for path in tqdm(lista_pdf_paths, desc="Processando PDFs")]
    if not dfs or any(df.empty for df in dfs):
        raise ErroRelatorio('Extração incompleta ou sem dados; envio bloqueado')
    origens = [origem for df in dfs for origem in df.attrs.get('origens', [])]
    for df in dfs:
        df.attrs.clear()
    resultado = pd.concat(dfs, ignore_index=True)
    if len(origens) != len(resultado):
        raise ErroRelatorio('Proveniência incompleta da extração')
    resultado.attrs['origens'] = origens
    return resultado

# ==============================================================================
# BLOCO 2: FUNÇÕES DE NLP E ANÁLISE DE CONTEÚDO
# ==============================================================================

def remover_caracteres_de_controle(texto):
    return "".join(char for char in texto if unicodedata.category(char)[0] != 'C' or char in ['\n', '\r', '\t']) if isinstance(texto, str) else ""

# ==============================================================================
# BLOCO 3: ORQUESTRADOR PRINCIPAL
# ==============================================================================

def salvar_previa(pasta, mensagem):
    (pasta / 'boletim.eml').write_text(mensagem, encoding='utf-8')


def main():
    iniciar_progresso(Path(ARQUIVO_SAIDA_CSV).with_name('progresso_ssp.log'))
    try:
        progresso('SSP iniciado: coleta, filtro por palavras-chave e análise dos blocos selecionados.')
        return executar()
    finally:
        encerrar_progresso()


def executar():
    """Função principal que orquestra todo o fluxo."""
    if not GEMINI_API_KEY:
        sys.exit("Encerrando: Chave de API ausente.")
    try:
        genai.configure(api_key=GEMINI_API_KEY)
        config = carregar_config()
    except Exception as exc:
        print(f"Falha de configuração; e-mail não enviado: {exc}")
        return 1
    os.makedirs(PASTA_DOWNLOAD, exist_ok=True)

    # --- FASE 1: DOWNLOAD E FILTRAGEM DE ARQUIVOS ---
    edicao = datetime.now(TIMEZONE_SP).date()
    date_str_api = edicao.isoformat()
    date_str = edicao.strftime("%d/%m/%Y")
    date_str_file = edicao.strftime("%Y%m%d")
    print(f"--- INICIANDO PROCESSO PARA {date_str} ---")
    tasks = []
    origens_pdf = {}
    arquivos_alvo = {f"{date_str_file}{s}" for s in TARGET_SUFFIXES}
    try:
        journals = consultar_api(f"{BASE_URL_JOURNALS}?date={date_str_api}")['items']
        if not isinstance(journals, list):
            raise ErroRelatorio('Lista de diários inválida')
        print(f"📋 Encontrados {len(journals)} diários (journals)")
        for j in journals:
            sections = consultar_api(f"{BASE_URL_SECTIONS}?journalId={j['id']}&date={date_str_api}")['items']
            if not isinstance(sections, list) or not sections:
                raise ErroRelatorio('Seções ausentes ou inválidas')
            print(f"   • {j['name']}: {len(sections)} seções")
            for s in sections:
                fname = f"{date_str_file}_{sanitize_filename(j['name'])}_{sanitize_filename(s['name'])}.pdf"
                pdf_url = consultar_url_edicao(j, s, date_str_api, fname in arquivos_alvo)
                if pdf_url:
                    tasks.append((pdf_url, os.path.join(PASTA_DOWNLOAD, fname)))
                    origens_pdf[caminho_origem(os.path.join(PASTA_DOWNLOAD, fname))] = {
                        'url_pdf': pdf_url, 'journal_id': j['id'], 'section_id': s['id'],
                        'data_edicao': date_str_api, 'caderno': f"{j['name']} – {s['name']}",
                    }
                    print(f"      → PDF: {s['name']}")
    except (requests.exceptions.RequestException, ValueError, KeyError) as e:
        print(f"Erro ao buscar diários; e-mail nao enviado: {e}")
        return 1
    if not tasks: print("Nenhum diário encontrado."); return

    try:
        successful_paths = baixar_colecao(tasks, download_pdf)
    except Exception as exc:
        print(f"Falha no download; e-mail nao enviado: {exc}")
        return 1
    if not successful_paths: print("Nenhum arquivo baixado; e-mail nao enviado."); return 1

    paths_to_process = [p for p in successful_paths if os.path.basename(p) in arquivos_alvo]
    if not paths_to_process: print("Nenhum arquivo alvo encontrado para processamento."); return

    # --- FASE 2: PROCESSAMENTO DE PDF E CRIAÇÃO DO DATAFRAME ---
    print(f"\nProcessando {len(paths_to_process)} arquivos filtrados...")
    try:
        df_diario_completo = processar_e_concatenar_pdfs(sorted(paths_to_process))
    except ErroRelatorio as exc:
        print(f'e-mail nao enviado: {exc}')
        return 1
    if df_diario_completo.empty: print("Nenhum dado extraído dos PDFs."); return
    df_diario_completo['Texto'] = df_diario_completo['Nome_decisao'] + " - " + df_diario_completo['Texto']
    df_diario_completo.to_csv(ARQUIVO_SAIDA_CSV, index=False)
    print(f"DataFrame intermediário salvo em '{ARQUIVO_SAIDA_CSV}'")

    # --- FASE 3/4: REGRAS E CONTEXTO DE NEGÓCIO SSP-SP ---
    regras = carregar_regras(NOME_ARQUIVO_REGRAS)
    resultados = df_diario_completo.apply(
        lambda row: selecionar_publicacao(row, regras), axis=1
    )
    df_pontuacao = pd.DataFrame(resultados.tolist(), index=df_diario_completo.index)
    df_final_gemini = pd.concat([df_diario_completo, df_pontuacao], axis=1)
    linhas_candidatas = [
        {**df_diario_completo.iloc[pos].to_dict(), **origem}
        for pos, origem in enumerate(df_diario_completo.attrs['origens'])
        if df_pontuacao.iloc[pos]['passou']
    ]
    candidatos = registrar_candidatos(linhas_candidatas, origens_pdf, date_str_api)
    df_final_gemini = df_final_gemini[df_final_gemini['passou']].drop_duplicates(subset=['Texto']).copy()
    if df_final_gemini.empty:
        print("Nenhuma publicação SSP-SP selecionada para análise da IA.")
        return
    progresso(f'Coleta e extração concluídas. Blocos selecionados pelo filtro: {len(candidatos)}.')

    # --- FASE 5: CHAMADA À API GEMINI E ENVIO DE E-MAIL ---
    print(f"\n--- {len(df_final_gemini)} pautas selecionadas. Preparando e enviando para o Gemini ---")

    try:
        from analise_unica import analisar
        pasta_auditoria = Path(PASTA_DOWNLOAD) / 'auditoria' / datetime.now(TIMEZONE_SP).strftime('%Y%m%dT%H%M%S%f')
        pasta_auditoria.mkdir(parents=True, exist_ok=False)
        (pasta_auditoria / 'candidatos.json').write_text(json.dumps(candidatos, ensure_ascii=False), encoding='utf-8')
        progresso(f'Auditoria desta execução: {pasta_auditoria}')
        modelo = genai.GenerativeModel(
            MODELO_GEMINI, generation_config={'response_mime_type': 'application/json'})
        chamadas_modelo = 0
        contador_lock = threading.Lock()

        def gerar(prompt, esquema=None):
            nonlocal chamadas_modelo
            with contador_lock:
                chamadas_modelo += 1
                numero = chamadas_modelo
            inicio = time.monotonic()
            (pasta_auditoria / f'prompt-{numero}.txt').write_text(prompt, encoding='utf-8')
            progresso(f'Análise Gemini: chamada {numero} ({len(prompt)} caracteres).')
            for tentativa in range(3):
                try:
                    resposta = gerar_extenso(MODELO_GEMINI, GEMINI_API_KEY, prompt, esquema, timeout=180)
                    break
                except Exception as exc:
                    codigo = getattr(exc, 'code', None) or getattr(getattr(exc, 'response', None), 'status_code', None)
                    if isinstance(exc, requests.Timeout): codigo = 504
                    if codigo not in {429, 500, 502, 503, 504} or tentativa == 2:
                        raise
                    progresso(f'Gemini chamada {numero}: falha transitória '
                              f'{type(exc).__name__}, código {codigo} '
                              f'(tentativa {tentativa + 1}/3); repetindo.')
                    time.sleep(5 * (tentativa + 1))
            if not resposta.candidates or resposta.candidates[0].finish_reason != 1:
                raise ErroRelatorio('Resposta do modelo interrompida ou bloqueada')
            progresso(f'Gemini chamada {numero}: resposta recebida em {time.monotonic() - inicio:.1f}s.')
            (pasta_auditoria / f'resposta-{numero}.json').write_text(resposta.text, encoding='utf-8')
            return resposta.text

        def contar_tokens(prompt):
            tokens = modelo.count_tokens(prompt, request_options={'timeout': 60, 'retry': None}).total_tokens
            progresso(f'Contexto SSP: {tokens} tokens, {len(prompt)} caracteres; textos preservados.')
            return tokens

        analises = analisar(candidatos, gerar, contar_tokens, config)
        boletim = montar_boletim(candidatos, analises, date_str_api, config)
        corpo_texto, corpo_html = renderizar(boletim, config)
        (pasta_auditoria / 'analises.json').write_text(json.dumps(analises, ensure_ascii=False), encoding='utf-8')
        (pasta_auditoria / 'boletim.json').write_text(json.dumps(boletim, ensure_ascii=False), encoding='utf-8')
    except Exception as exc:
        progresso(f'Falha na analise; e-mail nao enviado: {exc}')
        return 1

    progresso('Análise editorial e validação local concluídas; salvando a prévia local.')
    # Envio de E-mail
    assunto = f"Análise do Diário Oficial | SSP-SP - {date_str}"
    msg = MIMEMultipart('alternative')
    msg['From'], msg['To'], msg['Subject'] = GMAIL_USER, ", ".join(EMAIL_DESTINATARIOS), assunto
    msg.attach(MIMEText(corpo_texto, 'plain', 'utf-8'))
    msg.attach(MIMEText(corpo_html, 'html', 'utf-8'))
    try:
        salvar_previa(pasta_auditoria, msg.as_string())
        progresso("Prévia gravada. O disparo requer aprovação individual no painel.")
    except Exception as e:
        print(f"❌ Falha ao gravar a prévia: {e}")
        return 1
    return 0

if __name__ == "__main__":
    sys.exit(main())
