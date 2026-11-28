"""Döviz kuru: "dolar kaç tl" gibi sorulara link yerine doğrudan rakam (TCMB resmi kurları).

Kaynak: https://www.tcmb.gov.tr/kurlar/today.xml (ücretsiz, anahtar gerekmez, son iş günü kurları).
Dışarı kullanıcının sorusu GİTMEZ; yalnızca bu sabit dosya indirilir. 30 dk önbellekte tutulur.
"""
import re
import threading
import time
import xml.etree.ElementTree as ET

from app.core.config import settings
from app.services.intent import norm

URL = "https://www.tcmb.gov.tr/kurlar/today.xml"
CACHE_SECONDS = 30 * 60

# kullanıcının söyleyişi -> TCMB kodu
_NAMES = [
    ("USD", r"dolar|usd|amerikan doları"), ("EUR", r"euro|avro|eur\b|yuro"), ("GBP", r"sterlin|pound|gbp|ingiliz"),
    ("CHF", r"frank|chf"), ("JPY", r"japon yeni|\byen\b|jpy"), ("RUB", r"ruble|rub\b"), ("SAR", r"riyal|sar\b"),
    ("CNY", r"yuan|cny"), ("AZN", r"manat|azn"), ("CAD", r"kanada doları|cad\b"), ("AUD", r"avustralya doları|aud\b"),
    ("AED", r"dirhem|aed\b"),
]
_ASK = re.compile(r"kaç|ne kadar|kur|fiyat|\btl\b|lira|değer|oldu|bugün")
_AMOUNT = re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:bin\s*)?")

_cache: dict = {"at": 0.0, "data": None}
_lock = threading.Lock()


def detect(text: str) -> tuple[str, float] | None:
    """("USD", miktar) ya da None. Kanada/Avustralya doları "dolar"dan önce denenir."""
    t = norm(text)
    if not _ASK.search(t) or len(t.split()) > 10:
        return None
    for code, pat in sorted(_NAMES, key=lambda x: x[0] == "USD"):   # USD en son
        m = re.search(pat, t)
        if m:
            amount = 1.0
            before = t[:m.start()]
            nums = re.findall(r"(\d+(?:[.,]\d+)?)\s*(bin)?\s*$", before)
            if nums:
                n, thousand = nums[-1]
                amount = float(n.replace(",", ".")) * (1000 if thousand else 1)
            return code, amount
    return None


def _fetch() -> dict:
    import httpx
    for attempt in range(2):         # TCMB bağlantısı ara sıra TLS el sıkışmasında takılıyor: bir kez daha dene
        try:
            r = httpx.get(URL, timeout=max(settings.web_timeout, 12), follow_redirects=True)
            r.raise_for_status()
            break
        except httpx.HTTPError:
            if attempt:
                raise
    root = ET.fromstring(r.content)
    out = {"date": root.get("Tarih", ""), "rates": {}}
    for c in root.findall("Currency"):
        sell = c.findtext("ForexSelling") or c.findtext("BanknoteSelling")
        buy = c.findtext("ForexBuying")
        if sell and sell.strip():
            out["rates"][c.get("Kod")] = {"unit": int(c.findtext("Unit") or 1), "name": (c.findtext("Isim") or "").strip(),
                                         "sell": float(sell), "buy": float(buy) if buy and buy.strip() else None}
    return out


def get_rates() -> dict | None:
    with _lock:
        if _cache["data"] and time.time() - _cache["at"] < CACHE_SECONDS:
            return _cache["data"]
        try:
            data = _fetch()
        except Exception:
            return _cache["data"]          # internet yoksa eski veri varsa onu kullan
        _cache.update(at=time.time(), data=data)
        return data


def tl(x: float) -> str:
    """50695.5 -> "50.695,50" (Türkçe biçim)."""
    s = f"{x:,.2f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def _name(raw: str) -> str:
    """TCMB adı BÜYÜK harfli gelir: "ABD DOLARI" -> "ABD Doları" (Türkçe I/ı, İ/i kuralıyla)."""
    def cap(w: str) -> str:
        if w == "abd":
            return "ABD"
        return ("İ" if w[0] == "i" else w[0].upper()) + w[1:]
    return " ".join(cap(w) for w in norm(raw).split())


def answer(text: str) -> str | None:
    """Kur sorusuysa hazır cevap, değilse (veya kur alınamadıysa) None."""
    if not settings.web_search:
        return None
    found = detect(text)
    if not found:
        return None
    code, amount = found
    data = get_rates()
    if not data or code not in data["rates"]:
        return None
    r = data["rates"][code]
    per_one = r["sell"] / r["unit"]
    amount_txt = f"{amount:g}".replace(".", ",")
    main = f"{amount_txt} {_name(r['name'])} = {tl(per_one * amount)} TL"
    extra = f" (alış: {tl(r['buy'] / r['unit'] * amount)} TL)" if r["buy"] else ""
    return (f"{main}{extra}.\nKaynak: TCMB döviz satış kuru, {data['date']} tarihli bülten. "
            "Bankalardaki ve anlık piyasadaki kur biraz farklı olabilir.")
