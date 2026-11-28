"""Hava durumu: "istanbul'da hava nasıl", "yarın ankara'da yağmur var mı" sorularına doğrudan cevap.

Kaynak: Open-Meteo (https://open-meteo.com, ücretsiz, anahtar gerekmez). Dışarı YALNIZCA şehir adı gider
(soru cümlesi gitmez). Şehir söylenmezse OFIS_WEATHER_CITY kullanılır. 15 dk önbellek.
"""
import re
import threading
import time

from app.core.config import settings
from app.services.intent import norm

GEO = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST = "https://api.open-meteo.com/v1/forecast"
CACHE_SECONDS = 15 * 60

# Kesin hava kalıpları: "klima hava vermiyor" gibi destek soruları hava durumu sayılmasın
_ASK = re.compile(r"hava\s*(durumu|nasıl|kaç|sıcak|soğuk|yağmurlu|güzel|bozuk)|havalar|hava\s*$|kaç derece|derece kaç|"
                  r"sıcaklık kaç|yağmur (var|yağ)|kar (var|yağ)|yağış (var|olacak)|şemsiye")
_STOP = {"hava", "havalar", "durumu", "durum", "nasıl", "nasil", "bugün", "yarın", "şu", "an", "şimdi", "kaç", "derece",
         "sıcaklık", "yağmur", "yağış", "kar", "var", "mı", "mi", "mu", "mü", "ne", "için", "orada", "burada", "rüzgar",
         "rüzgâr", "soğuk", "sıcak", "olacak", "dışarısı", "dışarıda", "acaba", "bana", "söyle", "lütfen", "yağacak",
         "yağıyor", "mıdır", "midir", "dinyo", "de", "da", "ki", "bir", "çok", "olur", "musun", "misin", "hafta", "sonu"}
_SUFFIX = re.compile(r"['’]?(?:da|de|ta|te|daki|deki|nın|nin|nun|nün|ın|in|un|ün|ya|ye|a|e)$")

WMO = {0: "açık", 1: "çoğunlukla açık", 2: "parçalı bulutlu", 3: "kapalı", 45: "sisli", 48: "kırağılı sis",
       51: "hafif çisenti", 53: "çisenti", 55: "yoğun çisenti", 56: "dondurucu çisenti", 57: "dondurucu çisenti",
       61: "hafif yağmurlu", 63: "yağmurlu", 65: "kuvvetli yağmurlu", 66: "dondurucu yağmur", 67: "dondurucu yağmur",
       71: "hafif kar yağışlı", 73: "kar yağışlı", 75: "yoğun kar yağışlı", 77: "kar taneli",
       80: "hafif sağanak", 81: "sağanak yağışlı", 82: "şiddetli sağanak", 85: "kar sağanağı", 86: "yoğun kar sağanağı",
       95: "gök gürültülü fırtına", 96: "dolulu fırtına", 99: "şiddetli dolulu fırtına"}

_geo_cache: dict = {}
_wx_cache: dict = {}
_lock = threading.Lock()


def is_weather(text: str) -> bool:
    t = norm(text)
    return bool(_ASK.search(t)) and len(t.split()) <= 10


def city_candidates(text: str) -> list[str]:
    """Sorudaki olası şehir adları: "istanbul'da hava nasıl" -> ["istanbul"]."""
    words = re.findall(r"[a-zçğıöşü'’]+", norm(text))
    out = []
    # İki kelimelik şehirler önce denenir ("new york", "san francisco"): "new" tek başına Newark'ı bulur
    for a, b in zip(words, words[1:]):
        a0 = re.split(r"['’]", a)[0]
        b0 = _SUFFIX.sub("", re.split(r"['’]", b)[0]) if ("'" in b or "’" in b) else b
        if a0 not in _STOP and b0 not in _STOP and len(a0) >= 2 and len(b0) >= 3 and "'" not in a and "’" not in a:
            out.append(f"{a0} {b0}")
    for w in words:
        base = w.split("'")[0].split("’")[0] if ("'" in w or "’" in w) else w
        if base in _STOP or len(base) < 3:
            continue
        out.append(base)
        stripped = _SUFFIX.sub("", w)
        if stripped != base and len(stripped) >= 3 and stripped not in _STOP:
            out.append(stripped)
    return out


def _get(url: str, params: dict) -> dict:
    import httpx
    r = httpx.get(url, params=params, timeout=max(settings.web_timeout, 12))
    r.raise_for_status()
    return r.json()


_FOLD = str.maketrans("çğıöşüâîû", "cgiosuaiu")


def _fold(s: str) -> str:
    """Karşılaştırma için: küçük harf, Türkçe ve aksanlı harfler sadeleşir (Tōkyō -> tokyo, Kars -> kars)."""
    import unicodedata
    s = norm(s).translate(_FOLD)
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def pick_place(name: str, results: list[dict]) -> dict | None:
    """Arama servisi benzer isimleri de döndürür ("kars" -> önce Karşıyaka). Sıra:
    1) adı TAM eşleşen yerleşim yeri: Türkiye'deki, yoksa en kalabalık;
    2) tam eşleşme yoksa: yalnızca büyük şehir (>= 100 bin) ve adı sorulanla başlıyorsa; yoksa None (tahmin yok).
    Ülke adı ("almanya") -> {"country": ...}."""
    q = _fold(name)
    exact = [r for r in results if _fold(r.get("name", "")) == q]
    if any(str(r.get("feature_code", "")).startswith("PCL") for r in exact):
        return {"country": exact[0]["name"]}
    towns = [r for r in exact if str(r.get("feature_code", "")).startswith("PPL")]
    if towns:
        tr = [r for r in towns if r.get("country_code") == "TR"]
        best = tr[0] if tr else max(towns, key=lambda r: r.get("population") or 0)
    else:
        best = next((r for r in results if str(r.get("feature_code", "")).startswith("PPL")
                     and (r.get("population") or 0) >= 100_000 and _fold(r.get("name", "")).startswith(q)), None)
    if not best:
        return None
    return {"name": best["name"], "lat": best["latitude"], "lon": best["longitude"],
            "country": None if best.get("country_code") == "TR" else best.get("country", best.get("country_code"))}


def geocode(name: str) -> dict | None:
    """Şehir adı -> {name, lat, lon, country}. Ülke adıysa {"country": ...}."""
    key = name.lower()
    if key in _geo_cache:
        return _geo_cache[key]
    try:
        res = _get(GEO, {"name": name, "count": 10, "language": "tr", "format": "json"}).get("results") or []
    except Exception:
        return None
    found = pick_place(name, res)
    _geo_cache[key] = found
    return found


def forecast(place: dict) -> dict | None:
    key = (round(place["lat"], 2), round(place["lon"], 2))
    with _lock:
        hit = _wx_cache.get(key)
        if hit and time.time() - hit[0] < CACHE_SECONDS:
            return hit[1]
    try:
        data = _get(FORECAST, {
            "latitude": place["lat"], "longitude": place["lon"], "timezone": "Europe/Istanbul", "forecast_days": 2,
            "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m,relative_humidity_2m",
            "daily": "temperature_2m_max,temperature_2m_min,weather_code,precipitation_probability_max"})
    except Exception:
        return None
    with _lock:
        _wx_cache[key] = (time.time(), data)
    return data


def _n(x: float) -> str:
    return f"{x:.1f}".replace(".", ",").replace(",0", "")


def answer(text: str) -> str | None:
    if not settings.web_search or not is_weather(text):
        return None
    place = None
    for cand in city_candidates(text):
        place = geocode(cand)
        if place:
            break
    if not place:
        if city_candidates(text):          # şehir adı yazılmış ama bulunamadı: tahmin yürütme
            return None
        place = geocode(settings.weather_city)
    if not place:
        return None
    if "lat" not in place:                 # ülke adı: tek bir hava durumu yok
        return (f"{place['country']} için tek bir hava durumu yok, ülke çok geniş. Bir şehir yazar mısınız? "
                f"Örnek: \"Berlin'de hava nasıl\".")
    if place.get("country"):               # yurt dışı: hangi ülke olduğu da yazılsın (Paris, Fransa)
        place = dict(place, name=f"{place['name']} ({place['country']})")
    data = forecast(place)
    if not data:
        return None
    c, d = data.get("current") or {}, data.get("daily") or {}
    try:
        today = (f"Bugün en düşük {_n(d['temperature_2m_min'][0])}°C, en yüksek {_n(d['temperature_2m_max'][0])}°C"
                 f", yağış ihtimali %{d['precipitation_probability_max'][0]}.")
        tomorrow = (f"Yarın: {WMO.get(d['weather_code'][1], 'değişken')}, en düşük {_n(d['temperature_2m_min'][1])}°C, "
                    f"en yüksek {_n(d['temperature_2m_max'][1])}°C, yağış ihtimali %{d['precipitation_probability_max'][1]}.")
        now = (f"{place['name']}: şu an {_n(c['temperature_2m'])}°C (hissedilen {_n(c['apparent_temperature'])}°C), "
               f"{WMO.get(c['weather_code'], 'değişken')}. Rüzgâr {_n(c['wind_speed_10m'])} km/s, nem %{c['relative_humidity_2m']}.")
    except (KeyError, IndexError, TypeError):
        return None
    if "yarın" in norm(text):   # yarın soruluyorsa önce yarın, şehir adıyla
        tomorrow = tomorrow.replace("Yarın:", f"{place['name']} yarın:", 1)
        now = now.replace(f"{place['name']}: şu an", "Şu an", 1)
        return f"{tomorrow} {now} {today}\nKaynak: Open-Meteo."
    return f"{now} {today} {tomorrow}\nKaynak: Open-Meteo."
