"""Contratos offline do produto. Os testes do acervo e das filas usam Compose."""

# ruff: noqa: E402 -- o checkout usa duas raízes de importação, como o contêiner.

import copy
import os
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch

SERVER = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(SERVER), str(SERVER / "src")]
from prompta.api import Batch
from prompta.editorial import Draft, Topic, Quality, QualityBlock, build_report, verify
from prompta.policies import PILOT, digest, inventory
from prompta.rules import PolicyConfig, evaluate
from prompta.sources import Collection, ADAPTERS, trusted_url
from prompta.worker import deliver


class ProductTests(unittest.TestCase):
    def test_disconnect_after_data_records_uncertain_without_fallback(self):
        artifact = dict(
            contract=1,
            run="r",
            version=1,
            subject="Boletim",
            to=[PILOT],
            cc=[],
            bcc=[],
            attachments=[],
            html="ok",
            text="ok",
            items=[],
        )
        artifact["from"] = "boletins@prompta.invalid"
        c = MagicMock()
        c.execute.return_value.fetchone.return_value = dict(
            artifact=artifact,
            hash=digest(artifact),
            decision="aprovar",
            reviewer="humano",
            decided=True,
        )
        with (
            patch.dict(
                os.environ,
                PRODUCT_SMTP_HOST="capture",
                PRODUCT_SMTP_PORT="1025",
                PRODUCT_DELIVERY_PAUSED="false",
            ),
            patch("prompta.worker.ReceiptSMTP") as transport,
        ):
            smtp = transport.return_value.__enter__.return_value
            smtp.send_message.side_effect = ConnectionResetError()
            result = deliver(
                c,
                {
                    "id": "r",
                    "status": "APROVADO",
                    "journal": "ssp_sp",
                    "mode": "homologacao",
                },
                {"version": 1, "id": 12},
            )
            self.assertEqual(result, "RESULTADO_INCERTO")
            c.commit.assert_called_once()
            smtp.send_message.assert_called_once()
            args, kwargs = smtp.send_message.call_args
            self.assertEqual(kwargs["to_addrs"], [PILOT])
            self.assertEqual(str(args[0]["To"]), PILOT)
            self.assertIsNone(args[0]["Cc"])
            self.assertIsNone(args[0]["Bcc"])

    def test_delivery_rejects_modified_recipient_or_missing_approval_before_smtp(self):
        valid = dict(
            contract=1,
            run="r",
            version=1,
            subject="Boletim",
            to=[PILOT],
            cc=[],
            bcc=[],
            attachments=[],
            html="ok",
            text="ok",
            items=[],
        )
        valid["from"] = "boletins@prompta.invalid"
        for changes in (
            {"to": [PILOT, "extra@example.invalid"]},
            {"to": []},
            {"bcc": ["extra@example.invalid"]},
            {"cc": ["extra@example.invalid"]},
            {"cc": None},
            {"Resent-To": PILOT},
            {"headers": {"Bcc": PILOT}},
            {"subject": "Boletim\r\nCc: extra@example.invalid"},
            {"version": 2},
            {"from": "a@example.invalid, b@example.invalid"},
            {"run": "outro"},
        ):
            artifact = {**valid, **changes}
            report = dict(
                artifact=artifact,
                hash=digest(artifact),
                decision="aprovar",
                reviewer="humano",
                decided=True,
            )
            with (
                self.subTest(changes=changes),
                patch("prompta.worker.ReceiptSMTP") as transport,
            ):
                c = MagicMock()
                c.execute.return_value.fetchone.return_value = report
                with self.assertRaises(ValueError):
                    deliver(
                        c,
                        {
                            "id": "r",
                            "status": "APROVADO",
                            "journal": "ssp_sp",
                            "mode": "homologacao",
                        },
                        {"version": 1},
                    )
                transport.assert_not_called()
        for change in (
            {"reviewer": None},
            {"decided": None},
            {"decision": "rejeitar"},
            {"hash": "0" * 64},
        ):
            with (
                self.subTest(change=change),
                patch("prompta.worker.ReceiptSMTP") as transport,
            ):
                c = MagicMock()
                c.execute.return_value.fetchone.return_value = {
                    **report,
                    "artifact": valid,
                    "hash": digest(valid),
                    **change,
                }
                with self.assertRaises(ValueError):
                    deliver(
                        c,
                        {
                            "id": "r",
                            "status": "APROVADO",
                            "journal": "ssp_sp",
                            "mode": "homologacao",
                        },
                        {"version": 1},
                    )
                transport.assert_not_called()

    def test_migration_reconciles_every_rule(self):
        imported = list(inventory())
        self.assertEqual(sum(len(rows) for _, rows, _ in imported), 691)
        self.assertEqual({j.job_id for j, _, _ in imported}, set(ADAPTERS))
        for job, rows, meta in imported:
            self.assertEqual(meta["rows"], len(rows))
            self.assertFalse(meta["errors"])
            self.assertEqual(len(meta["sha256"]), 64)

    def test_future_and_duplicate_rejected(self):
        for ids, edition in [
            (["ssp_sp", "ssp_sp"], date(2026, 11, 27)),
            (["ssp_sp"], date.today() + timedelta(days=2)),
        ]:
            with self.assertRaises(ValueError):
                Batch(journal_ids=ids, edition_date=edition, mode="homologacao")

    def test_rule_precedence_and_conflicts(self):
        spec = {
            "id": "rotina",
            "priority": 5,
            "match": "all",
            "conditions": [
                {"field": "title", "operator": "contains", "value": "portaria"}
            ],
            "action": "exclude",
            "reason": "material de rotina",
        }
        config = PolicyConfig(business=[spec])
        self.assertFalse(
            evaluate(
                "ssp_sp",
                [{"id": "1", "term": "SSP", "weight": 3, "category": "órgão"}],
                config,
                {"title": "Portaria SSP"},
            )["selected"]
        )
        with self.assertRaises(ValueError):
            PolicyConfig(business=[spec, {**spec, "id": "outra"}])

    def test_reject_unknown_and_duplicate_sources(self):
        with self.assertRaises(QualityBlock):
            verify(
                Draft(
                    items=[Topic(title="A", summary="B", ids=["1", "1"])], excluded=[]
                ),
                ["1", "2"],
            )
        with self.assertRaises(ValueError):
            trusted_url(
                "https://doe.sp.gov.br.example.invalid/p", "doe.sp.gov.br".split()
            )

    def test_long_record_reassembled_and_hash_binds_envelope(self):
        data = Collection("ssp_sp", date(2026, 11, 27), lambda k, v: None)
        url = "https://www.doe.sp.gov.br/edicao"
        key = data.record("Executivo", url, b"fixture")
        data.act(key, "Portaria", "texto longo " * 2000, url, 2)

        def reply(run, agent, prompt, data, schema):
            if schema == Quality:
                return Quality(passed=True, findings=[])
            return Draft(
                items=[
                    Topic(
                        title="Portaria",
                        summary="Resumo curto",
                        ids=[r["id"] for r in data],
                    )
                ],
                excluded=[],
            )

        art = build_report(
            {
                "id": "teste",
                "destinations": [PILOT],
                "journal": "ssp_sp",
                "name": "SSP",
                "edition": data.edition,
            },
            data.acts,
            reply,
        )
        self.assertEqual(art["to"], [PILOT])
        self.assertEqual([e["id"] for e in art["items"][0]["evidence"]], ["1"])
        for field in (
            "from",
            "subject",
            "html",
            "text",
            "to",
            "cc",
            "bcc",
            "attachments",
            "version",
        ):
            other = copy.deepcopy(art)
            other[field] = "alterado"
            self.assertNotEqual(digest(art), digest(other))

    def test_budget_block_precedes_model(self):
        data = Collection("ssp_sp", date(2026, 11, 27), lambda k, v: None)
        data.act("sha", "Portaria", "fatos " * 3000, "https://doe.sp.gov.br", 1)
        row = {
            "id": "teste",
            "destinations": [PILOT],
            "journal": "ssp_sp",
            "name": "SSP",
            "edition": data.edition,
            "config": {"guardrails": {"max_model_chars": 2000, "max_model_calls": 1}},
        }
        with self.assertRaisesRegex(QualityBlock, "lotes"):
            build_report(
                row, data.acts, lambda *args: self.fail("Chamada fora do orçamento")
            )
