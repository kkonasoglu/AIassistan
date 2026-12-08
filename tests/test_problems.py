"""Sorun listesi: giriş yapan herkes okur, girişsiz erişilemez, silinmiş kayıt ve yazar bilgisi dönmez."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app
from app.services import users as u

H = {"X-Requested-With": "fetch"}
RECORDS = [{"id": "2", "title": "Yazıcı", "solution": "b", "author": "x", "deleted": False, "updated_at": "2"},
           {"id": "1", "title": "E-imza", "solution": "a", "author": "x", "deleted": False, "updated_at": "1"}]


class ProblemsApi(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        settings.data_dir = Path(self._tmp.name)
        u._fails.clear()
        self.c = TestClient(app, base_url="https://testserver", headers=H)
        self.c.__enter__()

    def tearDown(self):
        self.c.__exit__(None, None, None)
        self._tmp.cleanup()

    def test_requires_login(self):
        self.assertEqual(self.c.get("/api/problems").status_code, 401)

    def test_normal_user_can_read_sorted_without_author(self):
        self.c.post("/api/auth/setup", json={"username": "admin", "password": "sifre123"})
        self.c.post("/api/admin/users", json={"username": "ali", "password": "sifre123", "role": "user"})
        self.c.post("/api/auth/logout")
        self.c.post("/api/auth/login", json={"username": "ali", "password": "sifre123"})
        with patch("app.services.knowledge.list_all", return_value=RECORDS) as listing:
            r = self.c.get("/api/problems")
        self.assertEqual(r.status_code, 200)
        listing.assert_called_once_with()                       # silinmişler istenmez
        self.assertEqual([x["title"] for x in r.json()], ["E-imza", "Yazıcı"])
        self.assertEqual(set(r.json()[0]), {"id", "title", "solution"})
