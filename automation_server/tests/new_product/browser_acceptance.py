"""Navegação contra a API real, PostgreSQL de ensaio e mesmo proxy do console."""

import base64
import hmac
import os
import secrets
import time
from uuid import uuid4
from pathlib import Path
from psycopg.types.json import Jsonb

from playwright.sync_api import sync_playwright, expect

from prompta.db import transaction
from prompta.identity import new_otp, password_hash


def main():
    account = uuid4()
    email = f"{account}@example.invalid"
    password = secrets.token_urlsafe(20)
    otp = new_otp()
    with transaction() as c:
        c.execute(
            """INSERT INTO users(id,email,name,password,role,scopes,otp)
                  VALUES(%s,%s,'Admin de ensaio',%s,'admin',ARRAY['ssp_sp'],%s)""",
            (account, email, password_hash(password), otp),
        )
        previous_schedule = c.execute(
            "SELECT schedule FROM journals WHERE id='ssp_sp'"
        ).fetchone()["schedule"]
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(
                executable_path=os.getenv("PRODUCT_CHROMIUM"),
                args=["--disable-dev-shm-usage"],
            )
            page = browser.new_page()
            page.route(
                "**/api/v1/first-access",
                lambda route: route.fulfill(json={"email": email, "key": otp}),
            )
            page.goto("http://localhost/primeiro-acesso#" + "q" * 48)
            expect(
                page.get_by_role(
                    "img", name="QR Code para vincular esta conta ao autenticador"
                )
            ).to_be_visible()
            expect(page.get_by_text(otp, exact=True)).to_be_hidden()
            page.unroute("**/api/v1/first-access")
            page.goto("http://localhost")
            screenshots = os.getenv("PRODUCT_UI_SCREENSHOTS")
            page.evaluate("document.fonts.ready")
            for width in (360, 768, 1440):
                page.set_viewport_size({"width": width, "height": 900})
                expect(
                    page.get_by_role("heading", name="O poder público, em perspectiva.")
                ).to_be_visible()
                assert page.locator(".access-photo img").evaluate(
                    "img=>img.complete && img.naturalWidth>0"
                )
                assert page.evaluate(
                    "document.documentElement.scrollWidth<=window.innerWidth"
                )
                if screenshots:
                    page.screenshot(
                        path=str(Path(screenshots) / f"capa-{width}.png"),
                        full_page=True,
                    )
            page.get_by_role("link", name="Ajuda de acesso").click()
            help_box = page.locator("details[open]")
            expect(help_box).to_contain_text("fale com o administrador da sua equipe")
            expect(help_box).not_to_contain_text("primeiro-acesso-local.cmd")
            page.goto("http://localhost/primeiro-acesso")
            expect(page).to_have_url("http://localhost/login")
            expect(page.get_by_label("Senha", exact=True)).to_be_visible()
            page.get_by_role("link", name="Voltar ao início").click()
            page.get_by_role("link", name="Entrar na plataforma").click()
            if screenshots:
                page.screenshot(
                    path=str(Path(screenshots) / "login.png"), full_page=True
                )
            page.get_by_label("E-mail", exact=True).fill(email)
            page.get_by_label("Senha", exact=True).fill(password)
            expect(page.get_by_label("Código do autenticador")).to_have_count(0)
            page.get_by_role("button", name="Entrar", exact=True).click()
            expect(page.get_by_label("Código do autenticador")).to_be_visible()
            mac = hmac.digest(
                base64.b32decode(otp),
                (int(time.time()) // 30).to_bytes(8, "big"),
                "sha1",
            )
            pos = mac[-1] & 15
            page.get_by_label("Código do autenticador").fill(
                f"{(int.from_bytes(mac[pos:pos+4],'big')&0x7fffffff)%1000000:06d}"
            )
            page.get_by_role("button", name="Confirmar código").click()
            expect(page.get_by_role("heading", name="Painel principal")).to_be_visible()

            def navigate(name):
                menu = page.get_by_role("button", name="Abrir menu")
                if menu.is_visible():
                    menu.click()
                page.get_by_role("navigation", name="Navegação principal").get_by_role(
                    "button", name=name, exact=True
                ).click()

            def settings(tab):
                navigate("Configurações")
                page.get_by_role(
                    "navigation", name="Seções de Configurações"
                ).get_by_role("button", name=tab, exact=True).click()

            for width in (360, 768, 1440):
                page.set_viewport_size({"width": width, "height": 900})
                expect(
                    page.get_by_role("heading", name="Painel principal")
                ).to_be_visible()
                if screenshots:
                    page.screenshot(
                        path=str(Path(screenshots) / f"principal-{width}.png")
                    )
                assert page.evaluate(
                    "document.documentElement.scrollWidth<=window.innerWidth"
                )
                navigate("Processar edição")
                mode = page.get_by_label("Modalidade · America/Sao_Paulo")
                expect(mode).to_have_value("homologacao")
                expect(mode.locator("option")).to_have_count(1)
                expect(page.get_by_role("checkbox")).to_have_count(1)
                settings("Agendamentos")
                expect(page.get_by_role("switch")).to_be_visible()
                if screenshots:
                    page.screenshot(path=str(Path(screenshots) / f"agenda-{width}.png"))
                assert page.evaluate(
                    "document.documentElement.scrollWidth<=window.innerWidth"
                )
                settings("Políticas")
                expect(page.get_by_label("Filtrar palavras")).to_be_visible()
                assert page.evaluate(
                    "document.documentElement.scrollWidth<=window.innerWidth"
                )
                navigate("Painel principal")
            settings("Agendamentos")
            page.get_by_label("Fuso horário").select_option("UTC")
            page.get_by_label("Horário 1 da faixa 1", exact=True).fill("07:15")
            page.get_by_role("button", name="Adicionar horário", exact=True).click()
            page.get_by_label("Horário 2 da faixa 1").fill("11:30")
            from datetime import datetime, timezone

            tomorrow = (datetime.now(timezone.utc).weekday() + 1) % 7
            for n, name in enumerate(
                [
                    "Segunda-feira",
                    "Terça-feira",
                    "Quarta-feira",
                    "Quinta-feira",
                    "Sexta-feira",
                    "Sábado",
                    "Domingo",
                ]
            ):
                day = page.get_by_role("button", name=name, exact=True)
                if (day.get_attribute("aria-pressed") == "true") != (n == tomorrow):
                    day.click()
            switch = page.get_by_role("switch")
            if switch.get_attribute("aria-checked") != "true":
                switch.click()
            page.get_by_role("button", name="Salvar e sincronizar").click()
            expect(
                page.get_by_text("Sincronizada com o agendador", exact=False)
            ).to_be_visible(timeout=60000)
            page.reload()
            expect(switch).to_be_checked()
            expect(page.get_by_label("Horário 2 da faixa 1")).to_have_value("11:30")
            switch.click()
            page.get_by_role("button", name="Salvar e sincronizar").click()
            expect(
                page.get_by_text("Sincronizada com o agendador", exact=False)
            ).to_be_visible(timeout=60000)
            navigate("Processar edição")
            page.get_by_role("button", name="Solicitar processamento").click()
            monitor = page.locator(".run-monitor")
            expect(monitor).to_be_visible()
            expect(monitor).to_contain_text(
                "Salvar o resultado para revisão", timeout=90000
            )
            expect(monitor).to_contain_text("Tempo de processamento")
            expect(monitor).to_contain_text("Indexar os trechos no OpenSearch")
            settings("Políticas")
            previous = page.request.get(
                "http://localhost/api/v1/journals/ssp_sp/policies"
            ).json()[0]
            page.get_by_role("button", name="Adicionar termo").click()
            row = page.get_by_role("table").get_by_role("row").nth(1)
            row.get_by_role("textbox").first.fill("ensaio de homologação")
            row.get_by_role("spinbutton").fill("3")
            row.get_by_role("textbox").last.fill("institucional")
            page.get_by_label("Texto para simulação").fill("ensaio de homologação")
            page.get_by_role("button", name="Simular", exact=True).click()
            expect(page.locator("pre")).to_contain_text('"selected": true')

            def publish():
                with page.expect_response(
                    lambda r: r.url.endswith("/policies") and r.request.method == "POST"
                ) as draft:
                    page.get_by_role("button", name="Salvar rascunho").click()
                assert draft.value.status == 201, draft.value.text()
                with page.expect_response(
                    lambda r: r.url.endswith("/publish")
                ) as result:
                    page.get_by_role("button", name="Publicar versão salva").click()
                assert result.value.ok, result.value.text()

            publish()
            page.get_by_label("Carregar regras de uma versão").select_option(
                str(previous["version"])
            )
            publish()
            restored = page.request.get(
                "http://localhost/api/v1/journals/ssp_sp/policies"
            ).json()[0]
            assert restored["published"] and restored["rules"] == previous["rules"]
            assert restored["version"] == previous["version"] + 2
            settings("Restrições de pauta")
            label = "Orientação de ensaio " + account.hex
            page.get_by_label("Orientação editorial").fill(
                'Suspender "' + label + '" até segunda ordem'
            )
            page.get_by_role("button", name="Sugerir tema").click()
            expect(page.get_by_label("Tema identificado")).to_have_value(label)
            page.get_by_role("button", name="Registrar proposta").click()
            page.get_by_role("button", name=label + " · proposto · v1").click()
            page.get_by_label("Motivo da decisão").fill(
                "Confirmação do ensaio de interface"
            )
            page.get_by_role("button", name="Confirmar suspensão").click()
            page.get_by_role("button", name=label + " · ativo · v2").click()
            page.get_by_label("Motivo da decisão").fill(
                "Encerramento do ensaio de interface"
            )
            page.get_by_role("button", name="Liberar tema").click()
            expect(
                page.get_by_role("button", name=label + " · liberado · v3")
            ).to_be_visible()
            assert page.request.get("http://localhost/api/v1/users").status == 403
            with transaction() as c:
                c.execute("UPDATE users SET role='root' WHERE id=%s", (account,))
            page.reload()
            navigate("Administração")
            expect(page.get_by_role("heading", name="Equipe")).to_be_visible()
            page.get_by_role("button", name="Papéis", exact=True).click()
            expect(page.get_by_role("heading", name="Papéis de acesso")).to_be_visible()
            expect(page.get_by_text("root", exact=True)).to_be_visible()
            if screenshots:
                page.screenshot(path=str(Path(screenshots) / "administracao.png"))
            page.get_by_role("button", name="Sair", exact=True).click()
            expect(
                page.get_by_role("link", name="Entrar na plataforma")
            ).to_be_visible()
            browser.close()
    finally:
        with transaction() as c:
            c.execute(
                "UPDATE journals SET schedule=%s WHERE id='ssp_sp' AND schedule->>'owner'=%s",
                (Jsonb(previous_schedule), str(account)),
            )
            c.execute(
                "UPDATE users SET active=false,role='admin' WHERE id=%s", (account,)
            )
            c.execute("DELETE FROM sessions WHERE account=%s", (account,))
    print("Console autenticado em 360, 768 e 1440 px. Escopo e logout verificados.")


if __name__ == "__main__":
    main()
