"""Döviz kuru (TCMB) ve internet sonuçlarından doğrulanmış kısa cevap."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app
from app.services import rates, websearch
from app.services import users as u
from tests.test_chat import events, text_of

H = {"X-Requested-With": "fetch"}
DATA = {"date": "27.11.2026", "rates": {
    "USD": {"unit": 1, "name": "ABD DOLARI", "sell": 50.6955, "buy": 50.6044},
    "JPY": {"unit": 100, "name": "JAPON YENİ", "sell": 31.8744, "buy": 31.6647}}}
WEB = [{"title": "Dolar kuru bugün", "snippet": "Dolar 50,69 lira seviyesinde işlem görüyor.", "url": "https://example.com/a"}]


class Rates(unittest.TestCase):
    def setUp(self):
        rates._cache.update(at=0.0, data=None)

    def test_detect(self):
        self.assertEqual(rates.detect("dolar kaç tl"), ("USD", 1.0))
        self.assertEqual(rates.detect("100 dolar kaç lira"), ("USD", 100.0))
        self.assertEqual(rates.detect("5 bin euro kaç tl"), ("EUR", 5000.0))
        self.assertEqual(rates.detect("kanada doları ne kadar"), ("CAD", 1.0))
        for q in ("dolar", "yazıcı çalışmıyor", "konnektör kaç dakikada düzelir"):
            self.assertIsNone(rates.detect(q), q)

    def test_answer_gives_number_not_link(self):
        with patch.object(settings, "web_search", True), patch.object(rates, "_fetch", return_value=DATA):
            a = rates.answer("100 dolar kaç tl")
        self.assertIn("100 ABD Doları = 5.069,55 TL", a)
        self.assertIn("TCMB", a)
        self.assertNotIn("http", a)

    def test_unit_is_respected(self):
        with patch.object(settings, "web_search", True), patch.object(rates, "_fetch", return_value=DATA):
            self.assertIn("= 0,32 TL", rates.answer("yen kaç tl"))

    def test_offline_or_disabled_returns_none(self):
        with patch.object(settings, "web_search", False):
            self.assertIsNone(rates.answer("dolar kaç tl"))
        with patch.object(settings, "web_search", True), patch.object(rates, "_fetch", side_effect=OSError):
            self.assertIsNone(rates.answer("dolar kaç tl"))

    def test_cache(self):
        with patch.object(settings, "web_search", True), patch.object(rates, "_fetch", return_value=DATA) as f:
            rates.answer("dolar kaç tl"); rates.answer("dolar ne kadar")
        self.assertEqual(f.call_count, 1)


class DirectAnswer(unittest.TestCase):
    def test_numbers_must_come_from_results(self):
        self.assertEqual(websearch.check_answer("Dolar 50,69 lira.", WEB), "Dolar 50,69 lira.")
        self.assertIsNone(websearch.check_answer("Dolar 42,10 lira.", WEB))       # uydurma rakam
        self.assertIsNone(websearch.check_answer("NET_CEVAP_YOK", WEB))
        self.assertIsNone(websearch.check_answer("bakınız https://x.com", WEB))

    def test_model_failure_gives_none(self):
        with patch("app.services.llm.complete_text", side_effect=ConnectionError):
            self.assertIsNone(websearch.direct_answer("dolar", WEB))


class Flow(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        settings.data_dir = Path(self._tmp.name)
        u._fails.clear()
        rates._cache.update(at=0.0, data=None)
        self.cl = TestClient(app, base_url="https://testserver", headers=H)
        self.cl.__enter__()
        self.cl.post("/api/auth/setup", json={"username": "kerem", "password": "sifre123"})
        self.cid = self.cl.post("/api/chat/conversations").json()["id"]

    def tearDown(self):
        self.cl.__exit__(None, None, None)
        self._tmp.cleanup()

    def ask(self, msg):
        return events(self.cl.post(f"/api/chat/conversations/{self.cid}/stream", json={"message": msg}))

    def test_rate_question_answered_directly(self):
        with patch.object(settings, "web_search", True), patch.object(rates, "_fetch", return_value=DATA), \
             patch("app.services.websearch.search") as ws, patch("app.services.rag.search") as rs:
            ev = self.ask("dolar kaç tl")
        ws.assert_not_called(); rs.assert_not_called()
        self.assertIn("1 ABD Doları = 50,70 TL", text_of(ev))

    def test_web_answer_shown_above_source_cards(self):
        with patch.object(settings, "web_search", True), patch.object(settings, "web_answer", True), \
             patch("app.services.rag.search", return_value=[]), patch("app.services.rag.count", return_value=3), \
             patch("app.services.websearch.search", return_value=WEB), \
             patch("app.services.llm.complete_text", return_value="Dolar 50,69 lira seviyesinde."):
            ev = self.ask("piyasada durum ne")
        self.assertTrue(text_of(ev).startswith("Dolar 50,69 lira seviyesinde."))
        self.assertIn(settings.web_answer_note, text_of(ev))
        self.assertTrue([e for e in ev if e["type"] == "cards"])

    def test_unverified_web_answer_falls_back_to_cards_note(self):
        with patch.object(settings, "web_search", True), patch.object(settings, "web_answer", True), \
             patch("app.services.rag.search", return_value=[]), patch("app.services.rag.count", return_value=3), \
             patch("app.services.websearch.search", return_value=WEB), \
             patch("app.services.llm.complete_text", return_value="Dolar 39 lira."):
            ev = self.ask("piyasada durum ne")
        self.assertEqual(text_of(ev), settings.web_auto_prefix + settings.web_note)


if __name__ == "__main__":
    unittest.main()
