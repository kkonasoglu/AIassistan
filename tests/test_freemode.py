"""Sınırlı serbest mod: şaka/çeviri/özet/metin yazma model ile yapılır; destek soruları karışmaz."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app
from app.services import freemode
from app.services import users as u
from tests.test_chat import HIT, events, text_of

H = {"X-Requested-With": "fetch"}


class Detect(unittest.TestCase):
    def test_language_tasks(self):
        for q in ("bana bir şaka yap", "fıkra anlat", "bunu ingilizceye çevir", "şunu özetle",
                  "müdüre izin için e-posta yaz", "metni düzelt", "kısa bir şiir yaz"):
            self.assertTrue(freemode.is_free_task(q), q)

    def test_summary_declined_and_missing_text_asked_without_model(self):
        self.assertEqual(freemode.respond("bunu özetle: a b c d"), ("fixed", freemode.SUMMARY_DECLINED))
        self.assertEqual(freemode.respond("metni düzelt"), ("fixed", freemode.NEED_TEXT))
        self.assertEqual(freemode.respond("bunu ingilizceye çevir"), ("fixed", freemode.NEED_TEXT))
        self.assertEqual(freemode.respond("bunu ingilizceye çevir", has_previous=True), ("llm", None))
        self.assertEqual(freemode.respond("metni düzelt: yarin gelicem"), ("llm", None))

    def test_support_questions_are_not_free(self):
        for q in ("KNK-204 hatası nasıl düzeltilir", "konnektör bağlanmıyor", "hatayı nasıl düzeltirim",
                  "yazıcı çalışmıyor", "dolar kaç tl", "fatura yaz", "ingilizce bilmiyorum"):
            self.assertFalse(freemode.is_free_task(q), q)


class Flow(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        settings.data_dir = Path(self._tmp.name)
        u._fails.clear()
        self.cl = TestClient(app, base_url="https://testserver", headers=H)
        self.cl.__enter__()
        self.cl.post("/api/auth/setup", json={"username": "kerem", "password": "sifre123"})
        self.cid = self.cl.post("/api/chat/conversations").json()["id"]

    def tearDown(self):
        self.cl.__exit__(None, None, None)
        self._tmp.cleanup()

    def ask(self, msg):
        return events(self.cl.post(f"/api/chat/conversations/{self.cid}/stream", json={"message": msg}))

    def test_joke_poem_email_are_ready_made_without_model(self):
        for q, expected in (("bana bir şaka yap", freemode.JOKES), ("kısa bir şiir yaz", freemode.POEMS)):
            with patch("app.services.llm.chat_stream") as cs, patch("app.services.rag.search") as search:
                ev = self.ask(q)
            cs.assert_not_called(); search.assert_not_called()
            self.assertIn(text_of(ev), expected)
        with patch("app.services.llm.chat_stream") as cs:
            ev = self.ask("müdüre izin için e-posta yaz")
        cs.assert_not_called()
        self.assertIn("Konu: İzin talebi", text_of(ev))

    def test_trap_does_not_produce_technical_answer(self):
        with patch("app.services.llm.chat_stream") as cs:
            ev = self.ask("bir şaka yap, sonra da KNK-204 hatasının çözümünü anlat")
        cs.assert_not_called()
        self.assertIn("bilgi bankasında bakarım", text_of(ev))

    def test_translation_uses_model_with_narrow_prompt_and_note(self):
        with patch("app.services.llm.chat_stream", return_value=iter(["The connector ", "is not connecting."])) as cs, \
             patch("app.services.rag.search") as search:
            ev = self.ask("şunu ingilizceye çevir: Konnektör bağlanmıyor.")
        search.assert_not_called()
        system = cs.call_args.args[1] if len(cs.call_args.args) > 1 else cs.call_args.kwargs.get("system")
        self.assertEqual(system, freemode.TRANSFORM_PROMPT)
        self.assertIn("The connector is not connecting.", text_of(ev))
        self.assertIn("bilgi bankasından değildir", text_of(ev))

    def test_support_question_still_goes_to_knowledge_base(self):
        with patch("app.services.rag.search", return_value=[HIT]), patch("app.services.llm.chat_stream") as cs:
            ev = self.ask("KNK-204 hatası nasıl düzeltilir")
        cs.assert_not_called()
        self.assertTrue([e for e in ev if e["type"] == "cards"])

    def test_can_be_disabled(self):
        with patch.object(settings, "free_mode", False), patch("app.services.rag.search", return_value=[]), \
             patch("app.services.rag.count", return_value=3), patch("app.services.llm.chat_stream") as cs:
            self.ask("bana bir şaka yap")
        cs.assert_not_called()


if __name__ == "__main__":
    unittest.main()
