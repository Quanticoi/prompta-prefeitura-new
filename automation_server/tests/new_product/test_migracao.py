"""Caracterização offline da base entregue. Executar pelo unittest discover."""
import csv
import io
import sys
import tempfile
import unittest
from pathlib import Path

SERVER = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SERVER))

from core.jobs import AUTOMATION_JOBS, JOBS_BY_ID
from automations.ssp_sp.regras_negocio import carregar_regras, selecionar_publicacao

# Contagem e largura da referência de migração de ffbd035.
CATALOGO = {
    "ssp_sp": (161, 3), "governo_sp": (47, 3), "governo_federal": (89, 3),
    "dou_seta": (47, 3), "automacao_rj": (85, 3), "pref_saquarema": (122, 3),
    "prefeitura_diario": (70, 5), "prefeitura_diario_teste": (70, 5),
}


def ler_linhas(job):
    path = job.folder_path(SERVER) / job.csv_file
    data = path.read_bytes()
    try:
        content = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        content = data.decode("cp1252")
    return [row for row in csv.reader(io.StringIO(content), delimiter=";") if any(row)]


class SelecaoEditorialUnitTests(unittest.TestCase):
    def setUp(self):
        self.regras = [
            {"Termo": "polícia civil", "Forca": 3, "Categoria": "polícias"},
            {"Termo": "PM", "Forca": 1, "Categoria": "sigla ambígua"},
        ]

    def selecionar(self, **campos):
        return selecionar_publicacao(campos, self.regras)

    def test_orgao_forte_da_contexto_a_texto_de_pessoal(self):
        item = self.selecionar(**{"SETOR-ÓRGÃO": "POLICIA CIVIL", "Texto": "Designa servidora."})
        self.assertTrue(item["passou"])
        self.assertEqual(item["categoria_gatilho"], "polícias")

    def test_sigla_isolada_nao_libera_publicacao(self):
        item = self.selecionar(Texto="Portaria PM nº 45")
        self.assertFalse(item["passou"])
        self.assertEqual(item["termos_encontrados"], "PM")

    def test_substring_nao_conta_como_sigla(self):
        item = self.selecionar(Texto="Relatório de desempenho do veículo ABCPM")
        self.assertEqual(item["termos_encontrados"], "")

    def test_preserva_dois_gatilhos_e_elimina_repeticao(self):
        item = self.selecionar(Texto="PM e Polícia Civil. Outra nota da PM.")
        self.assertEqual(set(item["termos_encontrados"].split(", ")), {"PM", "polícia civil"})
        self.assertTrue(item["passou"])

    def test_importador_ssp_rejeita_termo_vazio(self):
        with tempfile.TemporaryDirectory() as tmp:
            csv_file = Path(tmp) / "invalido.csv"
            csv_file.write_text("Termo;Forca;Categoria\n  ;3;teste\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "vazio"):
                carregar_regras(csv_file)


class CatalogoIntegrationTests(unittest.TestCase):
    def test_catalogo_integra_oito_scripts_e_fontes_de_regras(self):
        self.assertEqual(set(JOBS_BY_ID), set(CATALOGO))
        self.assertEqual(len(AUTOMATION_JOBS), len(CATALOGO))
        self.assertEqual(len({job.workflow_file for job in AUTOMATION_JOBS}), len(CATALOGO))
        for job in AUTOMATION_JOBS:
            with self.subTest(diario=job.job_id):
                self.assertTrue((job.folder_path(SERVER) / job.script).is_file())
                header, *rows = ler_linhas(job)
                count, width = CATALOGO[job.job_id]
                self.assertEqual(len(rows), count)
                self.assertEqual(len(header), width)
                self.assertTrue(all(len(row) == width and row[0].strip() for row in rows))

    def test_fonte_federal_compartilhada_possui_perfis_distintos(self):
        federal = {row[0].lower() for row in ler_linhas(JOBS_BY_ID["governo_federal"])[1:]}
        seta = {row[0].lower() for row in ler_linhas(JOBS_BY_ID["dou_seta"])[1:]}
        self.assertIn("enel", seta)
        self.assertTrue(federal - seta)
        self.assertTrue(seta - federal)

    def test_selecao_real_ssp_usa_csv_do_perfil(self):
        job = JOBS_BY_ID["ssp_sp"]
        rules = carregar_regras(job.folder_path(SERVER) / job.csv_file)
        entrou = selecionar_publicacao({"ÓRGÃO": "Secretaria da Segurança Pública",
                                        "Texto": "Designa servidora."}, rules)
        saiu = selecionar_publicacao({"ÓRGÃO": "Secretaria da Cultura",
                                       "Texto": "Portaria publicada."}, rules)
        self.assertTrue(entrou["passou"])
        self.assertIn("Secretaria da Segurança Pública", entrou["termos_encontrados"])
        self.assertFalse(saiu["passou"])
