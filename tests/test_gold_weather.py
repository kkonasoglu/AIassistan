"""Altın fiyatı (piyasa verisi, çapraz kontrollü) ve hava durumu (Open-Meteo): link yerine doğrudan cevap."""
import unittest
from unittest.mock import patch

from app.core.config import settings
from app.services import gold, rates, weather

GOLD = {"Update_Date": "2026-11-28 14:15:01",
        "gram-altin": {"Alış": "5.963,87", "Satış": "5.964,82"},
        "ceyrek-altin": {"Alış": "9.886,00", "Satış": "10.171,00"},
        "ons": {"Alış": "$3.653,86", "Satış": "$3.654,44"},
        "gumus": {"Alış": "71,34", "Satış": "71,44"}}
USD = {"date": "27.11.2026", "rates": {"USD": {"unit": 1, "name": "ABD DOLARI", "sell": 50.6955, "buy": 50.6044}}}
WX = {"current": {"temperature_2m": 16.7, "apparent_temperature": 16.4, "weather_code": 3, "wind_speed_10m": 5.6,
                  "relative_humidity_2m": 71},
      "daily": {"temperature_2m_min": [11.9, 8.5], "temperature_2m_max": [17.1, 12.9], "weather_code": [3, 61],
                "precipitation_probability_max": [0, 88]}}
IST = {"name": "İstanbul", "lat": 41.01, "lon": 28.95}


class Gold(unittest.TestCase):
    def setUp(self):
        gold._cache.update(at=0.0, data=None)
        self.p = [patch.object(settings, "web_search", True), patch.object(gold, "_fetch", return_value=GOLD),
                  patch.object(rates, "get_rates", return_value=USD)]
        for p in self.p:
            p.start()

    def tearDown(self):
        for p in self.p:
            p.stop()

    def test_detect(self):
        self.assertEqual(gold.detect("altın kaç tl")[0], "gram-altin")
        self.assertEqual(gold.detect("2 çeyrek ne kadar")[::3], ("ceyrek-altin", 2.0))
        self.assertEqual(gold.detect("5 gram altın kaç tl")[3], 5.0)
        for q in ("altın rengi ayakkabı", "dolar kaç tl", "yazıcı çalışmıyor"):
            self.assertIsNone(gold.detect(q), q)

    def test_answers_with_numbers(self):
        self.assertIn("Gram altın: 5.964,82 TL (satış), alış 5.963,87 TL", gold.answer("altın kaç tl"))
        self.assertIn("2 adet çeyrek altın: 20.342,00 TL", gold.answer("2 çeyrek ne kadar"))
        self.assertIn("5 gram altın: 29.824,10 TL", gold.answer("5 gram altın kaç tl"))
        self.assertIn("$3.654,44", gold.answer("ons altın kaç dolar"))
        self.assertIn("Truncgil", gold.answer("altın kaç tl"))

    def test_implausible_data_is_not_shown(self):
        bad = dict(GOLD, **{"gram-altin": {"Alış": "1.000,00", "Satış": "1.000,00"}})
        gold._cache.update(at=0.0, data=None)
        with patch.object(gold, "_fetch", return_value=bad):
            self.assertIsNone(gold.answer("altın kaç tl"))     # ons x kur ile uyuşmuyor: şüpheli

    def test_offline_returns_none(self):
        gold._cache.update(at=0.0, data=None)
        with patch.object(gold, "_fetch", side_effect=OSError):
            self.assertIsNone(gold.answer("altın kaç tl"))


class Weather(unittest.TestCase):
    def setUp(self):
        weather._geo_cache.clear(); weather._wx_cache.clear()

    def test_detect(self):
        for q in ("istanbul'da hava nasıl", "ankara hava durumu", "yarın izmir'de yağmur var mı", "bugün kaç derece"):
            self.assertTrue(weather.is_weather(q), q)
        for q in ("klima hava vermiyor", "hava kabarcığı var ekranda", "konnektör hatası"):
            self.assertFalse(weather.is_weather(q), q)
        self.assertEqual(weather.city_candidates("istanbul'da hava nasıl"), ["istanbul"])

    def test_answer_now_and_tomorrow(self):
        with patch.object(settings, "web_search", True), patch.object(weather, "geocode", return_value=IST), \
             patch.object(weather, "forecast", return_value=WX):
            a = weather.answer("istanbul'da hava nasıl")
            b = weather.answer("yarın istanbul'da yağmur var mı")
        self.assertTrue(a.startswith("İstanbul: şu an 16,7°C"))
        self.assertIn("kapalı", a)
        self.assertTrue(b.startswith("İstanbul yarın: hafif yağmurlu"))
        self.assertIn("%88", b)
        self.assertIn("Open-Meteo", a)

    def test_default_city_when_none_given(self):
        with patch.object(settings, "web_search", True), patch.object(weather, "geocode", return_value=IST) as g, \
             patch.object(weather, "forecast", return_value=WX):
            weather.answer("hava nasıl")
        g.assert_called_with(settings.weather_city)

    def test_unknown_city_does_not_guess(self):
        with patch.object(settings, "web_search", True), patch.object(weather, "geocode", return_value=None):
            self.assertIsNone(weather.answer("zzyzx'te hava nasıl"))

    def test_only_city_name_leaves(self):
        with patch.object(weather, "_get", return_value={"results": []}) as get:
            weather.geocode("istanbul")
        self.assertEqual(get.call_args.args[1]["name"], "istanbul")

    def test_exact_name_wins_over_similar(self):
        res = [{"name": "Karşıyaka", "country_code": "TR", "feature_code": "PPLA2", "population": 339624, "latitude": 38.4, "longitude": 27.1},
               {"name": "Kars", "country_code": "TR", "feature_code": "PPLA", "population": 96915, "latitude": 40.6, "longitude": 43.1}]
        self.assertEqual(weather.pick_place("kars", res)["name"], "Kars")      # Karşıyaka değil

    def test_foreign_city_and_country(self):
        res = [{"name": "Paris", "country_code": "FR", "country": "Fransa", "feature_code": "PPLC", "population": 2138551,
                "latitude": 48.85, "longitude": 2.35},
               {"name": "Paris", "country_code": "US", "feature_code": "PPLA2", "population": 24782, "latitude": 33.6, "longitude": -95.5}]
        p = weather.pick_place("paris", res)
        self.assertEqual((p["name"], p["country"]), ("Paris", "Fransa"))
        self.assertEqual(weather.pick_place("almanya", [{"name": "Almanya", "feature_code": "PCLI", "country_code": "DE"}]),
                         {"country": "Almanya", "country_code": "DE"})
        self.assertIsNone(weather.pick_place("xyz", [{"name": "Başka Köy", "feature_code": "PPL", "population": 50}]))

    def test_two_word_city_tried_first(self):
        self.assertEqual(weather.city_candidates("new york hava durumu")[0], "new york")

    def test_country_aliases(self):
        self.assertEqual(weather.country_in("abd'de hava nasıl"), ("abd", "US"))
        self.assertEqual(weather.country_in("türkiye hava durumu"), ("türkiye", "TR"))
        self.assertEqual(weather.country_in("güney kore hava durumu"), ("güney kore", "KR"))   # en uzun ad önce
        self.assertIsNone(weather.country_in("kars hava durumu"))

    def test_country_gives_capital_weather(self):
        berlin = {"name": "Berlin", "lat": 52.5, "lon": 13.4, "country": "Almanya"}
        with patch.object(settings, "web_search", True), patch.object(weather, "geocode", return_value=berlin) as g, \
             patch.object(weather, "forecast", return_value=WX):
            a = weather.answer("almanya'da hava nasıl")
        g.assert_called_with("Berlin", "DE")              # yalnızca Almanya'daki yerleşimler kabul edilir
        self.assertTrue(a.startswith("Almanya için başkentin hava durumu:"))
        self.assertIn("Berlin (Almanya): şu an", a)

    def test_capital_not_found_asks_for_city(self):
        with patch.object(settings, "web_search", True), patch.object(weather, "geocode", return_value=None):
            self.assertIn("şehir", weather.answer("almanya'da hava nasıl"))

    def test_disabled(self):
        with patch.object(settings, "web_search", False):
            self.assertIsNone(weather.answer("istanbul'da hava nasıl"))


if __name__ == "__main__":
    unittest.main()
