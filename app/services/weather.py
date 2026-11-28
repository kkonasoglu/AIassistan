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

# Ülke sorulunca başkentin hava durumu verilir (ISO ülke kodu -> başkent, arama servisindeki Türkçe adıyla)
CAPITALS = {
    "TR": "Ankara", "DE": "Berlin", "FR": "Paris", "GB": "Londra", "IT": "Roma", "ES": "Madrid", "PT": "Lizbon",
    "NL": "Amsterdam", "BE": "Brüksel", "CH": "Bern", "AT": "Viyana", "PL": "Varşova", "CZ": "Prag", "HU": "Budapeşte",
    "RO": "Bükreş", "BG": "Sofya", "GR": "Atina", "RS": "Belgrad", "HR": "Zagreb", "BA": "Saraybosna", "AL": "Tiran",
    "MK": "Üsküp", "XK": "Priştine", "SI": "Ljubljana", "SK": "Bratislava", "DK": "Kopenhag", "SE": "Stockholm",
    "NO": "Oslo", "FI": "Helsinki", "IE": "Dublin", "IS": "Reykjavik", "UA": "Kiev", "RU": "Moskova", "BY": "Minsk",
    "MD": "Kişinev", "LT": "Vilnius", "LV": "Riga", "EE": "Tallinn", "GE": "Tiflis", "AZ": "Bakü", "AM": "Erivan",
    "CY": "Lefkoşa", "US": "Washington", "CA": "Ottawa", "MX": "Meksiko", "BR": "Brasília", "AR": "Buenos Aires",
    "CL": "Santiago", "CO": "Bogota", "PE": "Lima", "VE": "Karakas", "CN": "Pekin", "JP": "Tokyo", "KR": "Seul",
    "IN": "Yeni Delhi", "PK": "İslamabad", "AF": "Kabil", "IR": "Tahran", "IQ": "Bağdat", "SY": "Şam", "LB": "Beyrut",
    "JO": "Amman", "IL": "Kudüs", "PS": "Ramallah", "SA": "Riyad", "AE": "Abu Dabi", "QA": "Doha", "KW": "Kuveyt",
    "BH": "Manama", "OM": "Maskat", "YE": "Sana", "EG": "Kahire", "LY": "Trablus", "TN": "Tunus", "DZ": "Cezayir",
    "MA": "Rabat", "SD": "Hartum", "ET": "Addis Ababa", "KE": "Nairobi", "NG": "Abuja", "ZA": "Pretoria",
    "SO": "Mogadişu", "KZ": "Astana", "UZ": "Taşkent", "TM": "Aşkabat", "KG": "Bişkek", "TJ": "Duşanbe",
    "MN": "Ulan Batur", "ID": "Cakarta", "MY": "Kuala Lumpur", "SG": "Singapur", "TH": "Bangkok", "VN": "Hanoi",
    "PH": "Manila", "BD": "Dakka", "AU": "Kanberra", "NZ": "Wellington",
}
# Arama servisinin Türkçe adla bulamadığı ya da ülke adıyla karıştırdığı başkentler: İngilizce adla aranır
_CAPITAL_QUERY = {"LT": "Vilnius", "MX": "Mexico City", "ID": "Jakarta", "KW": "Kuwait City", "TN": "Tunis",
                  "DZ": "Algiers", "SG": "Singapore"}

# Ülke adları (takma adlarıyla): arama servisi bazılarını köylerle karıştırıyor ("türkiye" -> Turki, Rusya)
COUNTRIES = {
    "türkiye": "TR", "turkiye": "TR", "almanya": "DE", "fransa": "FR", "ingiltere": "GB", "birleşik krallık": "GB",
    "italya": "IT", "ispanya": "ES", "portekiz": "PT", "hollanda": "NL", "belçika": "BE", "isviçre": "CH",
    "avusturya": "AT", "polonya": "PL", "çekya": "CZ", "çek cumhuriyeti": "CZ", "macaristan": "HU", "romanya": "RO",
    "bulgaristan": "BG", "yunanistan": "GR", "sırbistan": "RS", "hırvatistan": "HR", "bosna hersek": "BA",
    "arnavutluk": "AL", "kuzey makedonya": "MK", "makedonya": "MK", "kosova": "XK", "slovenya": "SI", "slovakya": "SK",
    "danimarka": "DK", "isveç": "SE", "norveç": "NO", "finlandiya": "FI", "irlanda": "IE", "izlanda": "IS",
    "ukrayna": "UA", "rusya": "RU", "belarus": "BY", "beyaz rusya": "BY", "moldova": "MD", "litvanya": "LT",
    "letonya": "LV", "estonya": "EE", "gürcistan": "GE", "azerbaycan": "AZ", "ermenistan": "AM", "kıbrıs": "CY",
    "kktc": "CY", "abd": "US", "amerika": "US", "amerika birleşik devletleri": "US", "kanada": "CA", "meksika": "MX",
    "brezilya": "BR", "arjantin": "AR", "şili": "CL", "kolombiya": "CO", "peru": "PE", "venezuela": "VE",
    "çin": "CN", "japonya": "JP", "güney kore": "KR", "kore": "KR", "hindistan": "IN", "pakistan": "PK",
    "afganistan": "AF", "iran": "IR", "irak": "IQ", "suriye": "SY", "lübnan": "LB", "ürdün": "JO", "israil": "IL",
    "filistin": "PS", "suudi arabistan": "SA", "arabistan": "SA", "birleşik arap emirlikleri": "AE", "bae": "AE",
    "katar": "QA", "kuveyt": "KW", "bahreyn": "BH", "umman": "OM", "yemen": "YE", "mısır": "EG", "libya": "LY",
    "tunus": "TN", "cezayir": "DZ", "fas": "MA", "sudan": "SD", "etiyopya": "ET", "kenya": "KE", "nijerya": "NG",
    "güney afrika": "ZA", "somali": "SO", "kazakistan": "KZ", "özbekistan": "UZ", "türkmenistan": "TM",
    "kırgızistan": "KG", "tacikistan": "TJ", "moğolistan": "MN", "endonezya": "ID", "malezya": "MY",
    "singapur": "SG", "tayland": "TH", "vietnam": "VN", "filipinler": "PH", "bangladeş": "BD", "avustralya": "AU",
    "yeni zelanda": "NZ",
}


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
    country = next((r for r in exact if str(r.get("feature_code", "")).startswith("PCL")), None)
    if country:
        return {"country": country["name"], "country_code": country.get("country_code")}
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


def geocode(name: str, country_code: str | None = None) -> dict | None:
    """Şehir adı -> {name, lat, lon, country}. Ülke adıysa {"country": ...}.
    country_code verilirse yalnızca o ülkedeki yerleşim yerleri kabul edilir (başkent araması)."""
    key = (name.lower(), country_code)
    if key in _geo_cache:
        return _geo_cache[key]
    try:
        res = _get(GEO, {"name": name, "count": 10, "language": "tr", "format": "json"}).get("results") or []
    except Exception:
        return None
    if country_code:
        towns = [r for r in res if r.get("country_code") == country_code
                 and str(r.get("feature_code", "")).startswith("PPL")]
        best = max(towns, key=lambda r: (str(r.get("feature_code")) == "PPLC", r.get("population") or 0), default=None)
        found = ({"name": best["name"], "lat": best["latitude"], "lon": best["longitude"],
                  "country": None if country_code == "TR" else best.get("country", country_code)} if best else None)
    else:
        found = pick_place(name, res)
    _geo_cache[key] = found
    return found


def country_in(text: str) -> tuple[str, str] | None:
    """Soruda ülke adı geçiyor mu? ("abd'de hava nasıl" -> ("Abd", "US")). En uzun ad önce eşleşir."""
    t = " " + re.sub(r"['’]\w*", "", norm(text)) + " "
    for name in sorted(COUNTRIES, key=len, reverse=True):
        if f" {name} " in t:
            return name, COUNTRIES[name]
    return None


def capital_of(code: str) -> dict | None:
    cap = CAPITALS.get(code)
    return geocode(_CAPITAL_QUERY.get(code, cap), code) if cap else None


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
    found_country = country_in(text)
    if found_country:                      # ülke soruldu: başkentin hava durumu
        place = {"country": None, "country_code": found_country[1], "label": found_country[0]}
    for cand in ([] if place else city_candidates(text)):
        place = geocode(cand)
        if place:
            break
    if not place:
        if city_candidates(text):          # şehir adı yazılmış ama bulunamadı: tahmin yürütme
            return None
        place = geocode(settings.weather_city)
    if not place:
        return None
    capital_note = ""
    if "lat" not in place:                 # ülke adı: başkentin hava durumu verilir
        code = place.get("country_code") or ""
        country = place.get("country") or next((n for n, c in COUNTRIES.items() if c == code), code)
        country = {"abd": "ABD", "bae": "BAE", "kktc": "KKTC"}.get(country, country[:1].replace("i", "İ").upper() + country[1:])
        cap_place = capital_of(code)
        if not cap_place or "lat" not in cap_place:
            return (f"{country} için başkenti bulamadım. Bir şehir yazar mısınız? Örnek: \"Berlin'de hava nasıl\".")
        place = cap_place
        capital_note = f"{country} için başkentin hava durumu:\n"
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
        return f"{capital_note}{tomorrow} {now} {today}\nKaynak: Open-Meteo."
    return f"{capital_note}{now} {today} {tomorrow}\nKaynak: Open-Meteo."
