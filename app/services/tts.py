"""Sesli yanıt (metinden konuşmaya): Supertonic 3, sunucuda, CPU'da, çevrimdışı. Türkçe kadın ve erkek ses.

Metin sunucuda sese çevrilip WAV olarak tarayıcıya gönderilir; hiçbir yere dışarı gönderilmez.
Ses modeli ilk kullanımda indirilir (internet gerekir) ve data/models/supertonic-3 altına kaydedilir;
klasör taşınınca model de taşınır, sonrasında internet gerekmez.

LİSANS: model OpenRAIL-M (ticari kullanım serbest; model klasöründeki LICENSE dosyasında kullanım
yasakları var: kişi taklidi, zararlı/yanlış içerik, tıbbi tavsiye vb.; içeriğin makine üretimi olduğu belli olmalı).
"""
import io
import re
import threading
import wave

from app.core.config import settings

_voice = None
_lock = threading.Lock()


class ModelUnavailable(Exception):
    """Ses modeli yüklenemedi (ör. ilk kurulumda internet yok)."""


def _load():
    from supertonic import TTS
    return TTS(model_dir=settings.tts_dir, auto_download=True)


def get_voice():
    global _voice
    with _lock:
        if _voice is None:
            try:
                _voice = _load()
            except Exception as e:
                raise ModelUnavailable(str(e)) from e
        return _voice


def is_loaded() -> bool:
    return _voice is not None


def preload() -> None:
    def work():
        try:
            get_voice()
        except ModelUnavailable:
            pass
    threading.Thread(target=work, daemon=True, name="tts-preload").start()


# ---------- metni sesli okunacak hale getir ----------
_URL = re.compile(r"https?://\S+")
_CODE = re.compile(r"\b([A-Za-z]{2,6})\s*-\s*(\d{2,5})\b")          # KNK-204 -> "K N K, 204"
_MARK = re.compile(r"[*_`#>|~\[\]{}<]+")
_EMOJI = re.compile("[\U0001F000-\U0001FAFF☀-➿⬀-⯿️]")
_STEP = re.compile(r"(?m)^\s*(\d{1,2})[.)]\s+")
# Okunuşu yazılışından farklı olanlar ve motorun tanımadığı simgeler
_SAY = ((re.compile(r"(?i)\bany\s?desk\b"), "Enidesk"), (re.compile("₺"), " lira"))


def clean_for_speech(text: str, limit: int | None = None) -> str:
    """Biçimlendirmeyi, bağlantıları ve simgeleri atar; hata kodlarını harf harf okunur yapar;
    uzunsa cümle sınırından keser."""
    limit = limit or settings.tts_max_chars
    t = _URL.sub(" ", text)
    for pattern, spoken in _SAY:
        t = pattern.sub(spoken, t)
    t = _EMOJI.sub(" ", t)
    t = _MARK.sub(" ", t)
    t = _CODE.sub(lambda m: f"{' '.join(m.group(1).upper())}, {m.group(2)}", t)
    t = _STEP.sub(lambda m: f"{m.group(1)}. adım: ", t)
    t = re.sub(r"\s*\n+\s*", ". ", t)                                  # satır sonu = kısa durak
    t = re.sub(r"([.!?…:;])\s*\.", r"\1", t)
    t = re.sub(r"\s+", " ", t).strip(" .")
    if len(t) > limit:
        cut = t[:limit]
        end = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
        t = (cut[:end + 1] if end > limit * 0.5 else cut.rsplit(" ", 1)[0]).strip()
    return t


VOICES = ("male", "female")


def _to_wav(samples, rate: int) -> bytes:
    """-1..1 arası ondalık örnekleri 16 bit tek kanallı WAV'a çevirir."""
    import numpy as np
    pcm = (np.clip(np.asarray(samples).reshape(-1), -1.0, 1.0) * 32767).astype("<i2")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm.tobytes())
    return buf.getvalue()


def synthesize(text: str, gender: str = "male") -> bytes:
    """Metni WAV'a çevirir. gender: "male" | "female". Okunacak bir şey kalmazsa b"" döner."""
    speech = clean_for_speech(text)
    if not re.search(r"\w", speech):
        return b""
    engine = get_voice()
    name = settings.tts_voice_female if gender == "female" else settings.tts_voice_male
    with _lock:                                  # tek motor örneği: aynı anda tek sentez
        style = engine.get_voice_style(name)

        def run(t):
            return engine.synthesize(t, style, lang=settings.stt_language,
                                     speed=settings.tts_speed, total_steps=settings.tts_steps)[0]
        try:
            samples = run(speech)
        except ValueError as e:                  # motorun tanımadığı simge: at ve yeniden dene
            if "unsupported character" not in str(e):
                raise
            bad = "".join(re.findall(r"'(.)'", str(e)))
            speech = speech.translate(str.maketrans(bad, " " * len(bad)))
            if not re.search(r"\w", speech):
                return b""
            samples = run(speech)
    return _to_wav(samples, engine.sample_rate)
