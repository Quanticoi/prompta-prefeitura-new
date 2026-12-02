"""Testes de integração de interface. Usar Chromium de teste dedicado e websockets."""
import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import urlopen

from websockets.sync.client import connect

HTML = Path(__file__).resolve().parents[3] / "docs/new-product/painel.html"


class PainelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        endpoint = os.getenv("CHROMIUM_TEST_ENDPOINT")
        if not endpoint:
            tmp = tempfile.TemporaryDirectory()
            cls.addClassCleanup(tmp.cleanup)
            chromium = os.getenv("CHROMIUM_BIN") or shutil.which("chromium") or shutil.which("google-chrome")
            if not chromium:
                raise RuntimeError("Instale Chromium ou defina CHROMIUM_BIN.")
            process = subprocess.Popen([
                chromium, "--headless", "--disable-gpu", "--remote-debugging-port=0",
                "--user-data-dir=" + tmp.name, HTML.as_uri()
            ])
            def stop():
                if process.poll() is None:
                    process.terminate()
                    process.wait(timeout=10)
            cls.addClassCleanup(stop)
            port_file = Path(tmp.name) / "DevToolsActivePort"
            for _ in range(100):
                if port_file.is_file() or process.poll() is not None:
                    break
                time.sleep(0.1)
            endpoint = "http://127.0.0.1:" + port_file.read_text().splitlines()[0]
        parsed = urlsplit(endpoint)
        if parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
            raise ValueError("Use o endpoint de um navegador de teste local.")
        with urlopen(endpoint.rstrip("/") + "/json/list", timeout=5) as response:
            targets = json.load(response)
        page = next(target for target in targets if target.get("type") == "page" and target["url"] == HTML.as_uri())
        cls.socket = connect(page["webSocketDebuggerUrl"], open_timeout=5)
        cls.addClassCleanup(cls.socket.close)
        cls.seq = 0

    def cdp(self, method, **params):
        self.__class__.seq += 1
        seq = self.__class__.seq
        self.socket.send(json.dumps({"id": seq, "method": method, "params": params}))
        while True:
            reply = json.loads(self.socket.recv(timeout=10))
            if reply.get("id") == seq:
                self.assertNotIn("error", reply)
                return reply["result"]

    def js(self, code):
        data = self.cdp("Runtime.evaluate", expression=code, returnByValue=True)
        self.assertNotIn("exceptionDetails", data)
        return data["result"].get("value")

    def setUp(self):
        self.cdp("Page.navigate", url=HTML.as_uri() + "?teste=" + self._testMethodName)
        for _ in range(100):
            if self.js("document.readyState === 'complete' && !!document.querySelector('[data-decide]')"):
                break
            time.sleep(0.05)
        else:
            self.fail("Painel não carregou.")
        self.resize(1440)

    def click(self, selector):
        self.js("document.querySelector(" + json.dumps(selector) + ").click()")

    def resize(self, width):
        self.cdp("Emulation.setDeviceMetricsOverride", width=width, height=900, deviceScaleFactor=1, mobile=False)

    def test_revisao_rejeicao_consulta_e_auditoria(self):
        self.click('[data-tab="Fontes"]')
        self.assertIn("Caderno do Estado", self.js("document.querySelector('.paper').textContent"))
        self.click('[data-tab="Qualidade"]')
        self.assertIn("2 de 2", self.js("document.querySelector('.paper').textContent"))
        self.click('[data-decide="Aprovado"]')
        self.click('#decisionForm button[type=submit]')
        self.assertTrue(self.js("document.querySelector('[data-decide]').disabled"))
        self.click('[data-report="1"]')
        self.click('[data-decide="Rejeitado"]')
        self.click('#decisionForm button[type=submit]')
        self.assertTrue(self.js("document.querySelector('dialog').open"))
        self.js("document.getElementById('reason').value='Rever a síntese'")
        self.click('#decisionForm button[type=submit]')
        self.click('[data-go="Consulta ao histórico"]')
        self.click('#ask')
        result = self.js("document.querySelector('#answer').textContent")
        self.assertIn("SSP-027", result)
        self.assertNotIn("DOU-018", result)
        self.click('[data-go="Histórico e logs"]')
        self.assertIn("DOU-018Rejeitado", self.js("document.querySelector('tbody').textContent"))

    def test_data_catalogo_e_parametro_independente(self):
        self.click('[data-go="Processar edição"]')
        self.click('#runForm button')
        batch = self.js("document.querySelector('#batch').textContent")
        for expected in ["8 perfil(is)", "27/11/2026", "rui.lima@fsbholding.com.br"]:
            self.assertIn(expected, batch)
        self.click('[data-go="Parâmetros"]')
        self.js("document.querySelector('#value').value='comissão'")
        self.click('#policyForm button')
        self.click('#simForm button')
        self.assertEqual(self.js("document.querySelector('#live').textContent"), "O trecho corresponde ao termo.")
        for idx, term in [(3, "energia"), (0, "comissão")]:
            self.js("document.querySelector('#journal').selectedIndex=" + str(idx))
            self.js("document.querySelector('#journal').dispatchEvent(new Event('change',{bubbles:true}))")
            self.assertEqual(self.js("document.querySelector('#value').value"), term)

    def test_larguras_e_navegacao(self):
        for width in (360, 768, 1440):
            with self.subTest(width=width):
                self.resize(width)
                self.click('[data-go="Usuários e roles"]')
                self.assertIn("Acessos da equipe", self.js("document.querySelector('#work').textContent"))
                self.click('[data-go="Revisão"]')
                self.assertEqual(self.js("window.innerWidth"), width)
                self.assertLessEqual(self.js("document.documentElement.scrollWidth"), width)


if __name__ == "__main__":
    unittest.main()
