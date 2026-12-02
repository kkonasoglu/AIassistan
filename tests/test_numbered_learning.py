"""Numaralı adımlar içeren metin kaydedilirken kullanıcının yapısı aynen korunur (gerçek e-imza metniyle)."""
import unittest
from unittest.mock import patch

from app.services import learning

ESIGN = """E-imza başvurusu nasıl yapılır
1. https://crm.arksigner.com/login sitesine giriş yapın ve başvuru formunu doldurun.
2. Kişinin bilgilerini girdikten sonra kaç yıllık e-imza istediğini seçin ve başvuruyu onaylayın.
3. Başvuru onaylandıktan sonra kişinin fiziksel kimliği yanında olmalı ve e-devletine ulaşabiliyor olmalıdır.
4. E-devlete girip arama kısmına "e-kayıt" yazın. Sonuçlarda çıkan "e-kayıt başvurusu onay işlemleri"ne tıklayın.
5. Çıkan ekranda iki kutu görünür: üstteki kutudan "Güvenli e-imza", alttaki kutudan "ArkSigner" seçip "Devam et" deyin.
6. Çıkan ekranda başvuru numarası görünür. Başvuru numarasına tıklayın, aşağıya doğru bir sekme açılır; orada "Onayla" butonuna tıklayın.
7. Çıkan ekranda aşağı kaydırıp kutuyu işaretleyin. Sizi başka bir yere göndermeye çalışabilir; bunu reddedip aşağıdaki "Onayla" butonuna basın.
8. "Çipli T.C. kimlik kartı / mavi kart" seçeneğini seçin.
9. Çıkan sayfada "Kartınızı taratın" ifadesine tıklayın ve kameranızla kartın arka yüzünü taratın.
10. Çıkan ekranda "Devam et", sonraki ekranda "Onayla ve devam et" deyin.
11. "Kimlik kartını taratın" butonuna basın ve kimliği NFC ile taratın (Android telefonlarda arka yüzde, iPhone'larda ön kameranın olduğu kısımda).
12. "Başarılı" mesajından sonra e-imzayı bilgisayara takın ve ArkSigner uygulamasını açın. Uygulamaya T.C. kimlik numarasını yazıp "Kontrol et" deyin; telefona bir kod gelir. Kodu girdikten sonra şifre işlemlerini yapın. "Onayla" dedikten sonra yükleme tamamlanır."""


class Numbered(unittest.TestCase):
    def test_every_number_is_exactly_one_step(self):
        title, steps = learning.numbered_structure(ESIGN)
        self.assertEqual(title, "E-imza başvurusu nasıl yapılır")
        self.assertEqual(len(steps), 12)
        self.assertTrue(steps[0].startswith("https://crm.arksigner.com/login"))        # adres büyük harfle başlamaz
        self.assertIn('"e-kayıt" yazın. Sonuçlarda çıkan', steps[3])                      # iki cümle tek adımda kalır
        self.assertIn("T.C. kimlik kartı / mavi kart", steps[7])                          # kısaltma noktası bölmez
        self.assertIn("T.C. kimlik numarasını", steps[11])
        self.assertTrue(steps[11].endswith("tamamlanır."))                                # son adım kesilmedi

    def test_structure_uses_it_without_the_model(self):
        with patch("app.services.llm.complete_text") as model:
            s = learning.structure(ESIGN)
        model.assert_not_called()
        self.assertEqual(s["by"], "numbered")
        self.assertIn("12. ", s["solution"])
        self.assertTrue(s["solution"].startswith("Çözüm adımları:\n1. https://"))

    def test_pasted_back_preview_with_header_and_broken_lines(self):
        pasted = "E-imza başvurusu nasıl yapılır\nÇözüm adımları:\n1. İlk adım burada.\n2. İkinci adım burada\ndevam eden satır.\n3. Üçüncü adım."
        title, steps = learning.numbered_structure(pasted)
        self.assertEqual(steps, ["İlk adım burada.", "İkinci adım burada devam eden satır.", "Üçüncü adım."])

    def test_not_numbered_falls_back_to_old_behaviour(self):
        self.assertIsNone(learning.numbered_structure("yazıcı çalışmıyor önce fişi kontrol et sonra güç düğmesine bas"))
        self.assertIsNone(learning.numbered_structure("1. tek adım\nbaşlık yok"))

    def test_abbreviation_does_not_split_in_basic_mode(self):
        title, steps = learning.basic_structure(
            "Kimlik sorunu. T.C. kimlik kartını taratın. Sonra vb. işlemleri yapın.")
        self.assertTrue(any("T.C. kimlik kartını taratın" in s for s in steps), steps)

    def test_more_than_fifteen_steps_kept(self):
        text = "Uzun liste\n" + "\n".join(f"{i}. Adım numarası {i}." for i in range(1, 21))
        self.assertEqual(len(learning.numbered_structure(text)[1]), 20)


if __name__ == "__main__":
    unittest.main()


class ChatFlow(unittest.TestCase):
    """Sohbet üzerinden: yapıştır + "bunu kaydet" -> 12 adımlı önizleme -> "evet" -> kayıt."""
    def setUp(self):
        import tempfile
        from pathlib import Path
        from fastapi.testclient import TestClient
        from app.core.config import settings
        from app.main import app
        from app.services import users as u
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        settings.data_dir = Path(self._tmp.name)
        u._fails.clear()
        self.cl = TestClient(app, base_url="https://testserver", headers={"X-Requested-With": "fetch"})
        self.cl.__enter__()
        self.cl.post("/api/auth/setup", json={"username": "admin", "password": "sifre123"})
        self.cid = self.cl.post("/api/chat/conversations").json()["id"]

    def tearDown(self):
        self.cl.__exit__(None, None, None)
        self._tmp.cleanup()

    def ask(self, msg):
        from tests.test_chat import events
        return events(self.cl.post(f"/api/chat/conversations/{self.cid}/stream", json={"message": msg}))

    def test_paste_preview_and_save(self):
        with patch("app.services.llm.complete_text") as model, patch("app.services.knowledge.add", return_value="id1") as add, \
             patch("app.services.knowledge.title_exists", return_value=False):
            ev = self.ask(ESIGN + "\nbunu kaydet")
            card = next(e for e in ev if e["type"] == "cards")["cards"][0]
            self.assertEqual(card["kind"], "draft")
            self.assertEqual(card["title"], "E-imza başvurusu nasıl yapılır")
            self.assertEqual(card["solution"].count("\n"), 12)                  # başlık satırı + 12 adım
            self.assertIn("Numaralı adımlarınızı olduğu gibi kullandım", "".join(e.get("text", "") for e in ev))
            self.ask("evet")
        model.assert_not_called()
        title, solution, author = add.call_args.args
        self.assertEqual(title, "E-imza başvurusu nasıl yapılır")
        self.assertEqual(solution, card["solution"])


class Flattened(unittest.TestCase):
    def test_single_line_with_inline_numbers_is_recovered(self):
        flat = " ".join(ESIGN.splitlines())
        title, steps = learning.numbered_structure(flat)
        self.assertEqual(title, "E-imza başvurusu nasıl yapılır")
        self.assertEqual(len(steps), 12)
        self.assertIn("T.C. kimlik kartı", steps[7])

    def test_random_digits_are_not_steps(self):
        self.assertIsNone(learning.numbered_structure("Kasa sorunu 5. katta 3. odada bulunur"))

    def test_learn_command_keeps_line_breaks(self):
        from app.services import intent
        got = intent.parse_learn_command("Başlık\n1. Bir\n2. İki\nbunu kaydet")
        self.assertEqual(got, "Başlık\n1. Bir\n2. İki")
        self.assertEqual(intent.parse_learn_command("sorun şu: yazıcı kapalı   bunu  kaydet"), "sorun şu: yazıcı kapalı")
