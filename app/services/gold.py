"""Altın / gümüş fiyatı: "altın kaç tl", "çeyrek ne kadar" gibi sorulara link yerine doğrudan rakam.

Kaynak: https://finans.truncgil.com/today.json (ücretsiz, anahtar gerekmez; RESMİ DEĞİL, piyasa verisi).
Güvenlik kontrolü: gram altın, ons (USD) x TCMB dolar kuru / 31,1035 ile karşılaştırılır; %8'den fazla
sapma varsa veri şüpheli sayılır ve cevap verilmez (internet aramasına düşülür).
Dışarı kullanıcının sorusu GİTMEZ; yalnızca bu sabit dosya indirilir. 10 dk önbellek.
"""
import re
import threading
import time

from app.core.config import settings
from app.services import rates
from app.services.intent import norm

URL = "https://finans.truncgil.com/today.json"
CACHE_SECONDS = 10 * 60
GRAM_PER_OUNCE = 31.1035

# kullanıcının söyleyişi -> (kaynak anahtarı, görünen ad, birim)
_KINDS = [
    ("ceyrek-altin", "Çeyrek altın", "adet", r"çeyrek"),
    ("yarim-altin", "Yarım altın", "adet", r"yarım"),
    ("cumhuriyet-altini", "Cumhuriyet altını", "adet", r"cumhuriyet"),
    ("tam-altin", "Tam altın", "adet", r"\btam\b"),
    ("ons", "Ons altın", "ons", r"\bons\b"),
    ("gumus", "Gümüş", "gram", r"gümüş"),
    ("gram-altin", "Gram altın", "gram", r"altın"),
]
_ASK = re.compile(r"kaç|ne kadar|fiyat|\btl\b|lira|değer|oldu|bugün|kuru")

_cache: dict = {"at": 0.0, "data": None}
_lock = threading.Lock()


def detect(text: str) -> tuple[str, str, str, float] | None:
    t = norm(text)
    if not _ASK.search(t) or len(t.split()) > 10 or not re.search(r"altın|çeyrek|gümüş|\bons\b", t):
        return None
    for key, name, unit, pat in _KINDS:
        m = re.search(pat, t)
        if m:
            nums = re.findall(r"(\d+(?:[.,]\d+)?)\s*(?:gram|adet|tane)?\s*$", t[:m.start()])
            amount = float(nums[-1].replace(",", ".")) if nums else 1.0
            return key, name, unit, amount
    return None


def _num(s: str) -> float:
    """'5.964,82' / '$3.653,86' -> 5964.82"""
    return float(s.replace("$", "").replace(".", "").replace(",", ".").strip())


def _fetch() -> dict:
    import httpx
    r = httpx.get(URL, timeout=max(settings.web_timeout, 12), follow_redirects=True,
                  headers={"User-Agent": "Mozilla/5.0"})
    r.raise_for_status()
    return r.json()


def get_prices() -> dict | None:
    with _lock:
        if _cache["data"] and time.time() - _cache["at"] < CACHE_SECONDS:
            return _cache["data"]
        try:
            data = _fetch()
        except Exception:
            return _cache["data"]
        _cache.update(at=time.time(), data=data)
        return data


def plausible(data: dict) -> bool:
    """Gram altın fiyatı ons x dolar kuru ile tutarlı mı? (Dolar kuru alınamazsa kontrol atlanır.)"""
    try:
        gram = _num(data["gram-altin"]["Satış"])
        ons_usd = _num(data["ons"]["Satış"])
    except (KeyError, ValueError, TypeError):
        return False
    usd = (rates.get_rates() or {}).get("rates", {}).get("USD")
    if not usd:
        return gram > 0
    expected = ons_usd * usd["sell"] / GRAM_PER_OUNCE
    return abs(gram - expected) / expected < 0.08


def answer(text: str) -> str | None:
    if not settings.web_search:
        return None
    found = detect(text)
    if not found:
        return None
    key, name, unit, amount = found
    data = get_prices()
    if not data or key not in data or not plausible(data):
        return None
    try:
        sell, buy = _num(data[key]["Satış"]), _num(data[key]["Alış"])
    except (KeyError, ValueError):
        return None
    fmt = (lambda x: f"${rates.tl(x)}") if key == "ons" else (lambda x: f"{rates.tl(x)} TL")
    if amount != 1:     # "5 gram altın", "2 adet çeyrek altın"
        n = f"{amount:g}".replace(".", ",")
        name = f"{n} gram altın" if key == "gram-altin" else f"{n} {unit} {name[0].lower() + name[1:]}"
    when = str(data.get("Update_Date", ""))
    return (f"{name}: {fmt(sell * amount)} (satış), alış {fmt(buy * amount)}.\n"
            f"Kaynak: piyasa verisi (Truncgil Finans), {when}. Kuyumcu ve bankalarda fiyat farklı olabilir.")
