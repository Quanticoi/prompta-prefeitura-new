"""Gera artefatos locais com fixtures sintéticas, sem modelo/rede/SMTP."""
from pathlib import Path
from test_relatorio import fixture_editorial
import relatorio_ssp as r

config = r.carregar_config()
candidatos, analises = fixture_editorial()
boletim = r.montar_boletim(candidatos, analises, '2026-10-22', config)
texto, html = r.renderizar(boletim, config)
aviso = 'PRÉVIA SINTÉTICA DE TESTE — fatos e URLs ilustrativos; não enviar como edição real.'
texto = aviso + '\n\n' + texto
html = html.replace('<h1>', '<p style="color:#8a3500">' + aviso + '</p><h1>', 1)
saida = Path(__file__).with_name('previas')
saida.mkdir(exist_ok=True)
(saida / 'boletim.html').write_text(html, encoding='utf-8')
(saida / 'boletim.txt').write_text(texto, encoding='utf-8')
print(saida)
