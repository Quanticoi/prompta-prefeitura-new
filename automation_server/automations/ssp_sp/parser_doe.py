"""Segmenta??o de atos estaduais com p?ginas de origem."""
import re

import fitz
import pandas as pd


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
                tag = (f'<span pagina="{page_num + 1}" font="{s["font"]}" size="{s["size"]}" color="{int_to_rgb(s["color"])}" '
                       f'bold="{"Bold" in fnt or "SemiBo" in fnt}">{s["text"].strip()}</span>')
                linhas_out.append(tag)
                base, topo_prox = s['bbox'][3], spans[i+1]['bbox'][1] if i + 1 < len(spans) else page.rect.height
                for lin in linhas_sep:
                    if base < lin.y0 < topo_prox: linhas_out.append("<-- LINHA SEPARADORA -->"); break
        dou_text = "\n".join(linhas_out)
        doc.close()
    except Exception as e: print(f"Erro ao ler PDF '{pdf_path}': {e}"); return pd.DataFrame()
    def parse_attrs(tag):
        if "<--" in tag: return {'type': 'LINHA_SEPARADORA'}
        attrs = {}
        attrs['font'] = (re.search(r'font="(.*?)"', tag) or [''])[0].replace('font="','').replace('"','')
        attrs['size'] = float((re.search(r'size="([\d\.]+)"', tag) or ['0'])[0].replace('size="','').replace('"',''))
        attrs['text'] = (re.search(r'>(.*?)</span>', tag, re.DOTALL) or [''])[0][1:-7].strip()
        attrs['type'] = 'TEXTO_FORMATADO'
        pagina = re.search(r'pagina="(\d+)"', tag)
        attrs['pagina'] = int(pagina.group(1)) if pagina else None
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
        metadados = []
        org, setor, dec = None, None, None
        ult_tipo, sep_recente = None, False
        def salvar():
            nonlocal dec
            if dec:
                dados.append({"ÓRGÃO": org, "SETOR-ÓRGÃO": setor, "ÁREA-SETOR-ÓRGÃO": None,
                              "Nome_decisao": ' '.join(dec.get('Nome_decisao', '').split()),
                              "Texto": ' '.join(dec.get('Texto', '').split())})
                paginas = dec.get('paginas', [])
                metadados.append({'_pdf_path': pdf_path,
                                  '_pagina_inicio': min(paginas) if paginas and None not in paginas else None,
                                  '_pagina_fim': max(paginas) if paginas and None not in paginas else None})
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
            if dec and tipo in {'Nome_decisao', 'Texto'}:
                dec.setdefault('paginas', []).append(attrs.get('pagina'))
            ult_tipo, sep_recente = tipo, False
        salvar()
        resultado = pd.DataFrame(dados)
        resultado.attrs['origens'] = metadados
        return resultado
    return processar_dou(dou_text)

