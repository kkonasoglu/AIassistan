"""Sınırlı serbest mod: bilgi gerektirmeyen küçük istekler (şaka, şiir, e-posta, çeviri, özet, düzeltme).

Ölçüldü (qwen2.5:3b, CPU): model VERİLEN metni dönüştürmede (çeviri/özet/düzeltme) iyi, sıfırdan
YAZMADA (şaka, şiir, e-posta) kötü: anlamsız cümleler ve tuzak sorularda uydurma teknik açıklama üretti.
Bu yüzden:
  - şaka / şiir / moral / e-posta  -> hazır, temiz içerik (kodla, anında, uydurma yok)
  - çeviri / özet / kısaltma / metin düzeltme -> model, dar talimatla, yalnızca verilen metin üzerinde
Teknik sorular hiçbir zaman buraya düşmez (görev fiili açıkça söylenmeli); model cevaplarının altında
"bilgi bankasından değildir" notu durur.
"""
import random
import re

from app.services.intent import norm

TRANSFORM_PROMPT = (
    "Bir ofiste çalışan kişiye yazı konusunda yardım ediyorsun. Yalnızca VERİLEN metin üzerinde istenen işlemi "
    "yap (çeviri veya yazım/imla düzeltme) ve sonucu doğrudan yaz; açıklama, "
    "selamlama veya soru ekleme. Metnin anlamını değiştirme, bilgi ekleme, uydurma. Çeviri istenirse yalnızca "
    "çeviriyi istenen dilde yaz; diğer işlerde Türkçe yaz. Metin verilmemişse yalnızca şunu yaz: "
    "'Hangi metni istediğinizi yazar mısınız? Örnek: bunu özetle: ...'"
)

JOKES = [
    "Bilgisayar neden üşümüş? Çünkü Windows'unu açık bırakmışlar! 😄",
    "Teknik destek: \"Bilgisayarı kapatıp açtınız mı?\" Kullanıcı: \"Evet, ışığı da kapatıp açtım, yine olmadı.\" 😄",
    "Excel'e neden hiç sır verilmez? Çünkü her şeyi hücre hücre yayar! 😄",
    "Wi-Fi ile aramız çok iyi: ben yaklaştıkça güçleniyor, ben uzaklaştıkça o da gidiyor. 😄",
    "Bilgisayarım \"güncelleme var\" dedi. Ben de \"bende de var: kahve molası\" dedim. 😄",
    "Klavye ile fare tartışmış. Klavye: \"Ben olmasam bir şey yazamazsın!\" Fare: \"Ben olmasam beni bulamazsın!\" Monitör sadece izlemiş. 😄",
    "Fare neden hep masanın üstünde durur? Çünkü yerde kedi var! 😄",
    "Yazıcıya \"neden hep sıkışıyorsun?\" diye sordum. \"Sen de her sabah servise sığmaya çalışıyorsun\" dedi. 😄",
    "Şifremi \"yanlış\" yaptım. Ne zaman unutsam sistem hatırlatıyor: \"Şifreniz yanlış.\" 😄",
    "Robotlar neden hiç sıkılmaz? Çünkü her şeyi otomatik yaparlar. Ben hariç, ben sizinle sohbet ediyorum! 😄",
]

POEMS = [
    "Sabah oldu, açıldı ekran,\nKahve geldi, başladı zaman.\nHata çıkarsa hiç üzülme,\nDinyo yanında her an.",
    "Klavye tıkır, fare tıkır,\nDosyalar sırayla akar gider.\nYorulsan da gülümse biraz,\nAkşam olur, mesai biter.",
    "Yazıcı sustu, kâğıt sıkıştı,\nKonnektör de biraz küstü.\nDert etme, adım adım bakarız,\nHer sorunun bir çözümü var üstü.",
]

MOTIVATION = [
    "Her çözülen sorun bir sonrakini kolaylaştırır. Siz harika gidiyorsunuz! 💪",
    "Bugün zor geçiyorsa bile unutmayın: en karışık hata bile adım adım çözülür. Buradayım! 💪",
    "Kısa bir mola, bir bardak su ve derin bir nefes. Sonra kaldığımız yerden devam! 💪",
]

EMAILS = {
    "izin": "Konu: İzin talebi\n\nSayın [Yöneticinin adı],\n\n[Tarih] tarihinde [sebep] nedeniyle izinli olmak istiyorum. "
            "Bu süre içindeki işlerimi [kişi/plan] ile ayarladım.\n\nOnayınızı rica ederim.\n\nSaygılarımla,\n[Adınız]",
    "özür": "Konu: Gecikme hakkında bilgilendirme\n\nSayın [Alıcının adı],\n\n[Konu] ile ilgili yaşanan gecikme için özür dileriz. "
            "Konuyu [tarih] tarihine kadar tamamlamayı planlıyoruz ve gelişmeleri size ileteceğiz.\n\n"
            "Anlayışınız için teşekkür ederiz.\n\nSaygılarımla,\n[Adınız]\n[Şirket]",
    "teşekkür": "Konu: Teşekkür\n\nSayın [Alıcının adı],\n\n[Konu] konusundaki desteğiniz için çok teşekkür ederim. "
                "Yardımınız işimizi büyük ölçüde kolaylaştırdı.\n\nSaygılarımla,\n[Adınız]",
    "toplantı": "Konu: Toplantı daveti: [Konu]\n\nSayın [Alıcının adı],\n\n[Konu] hakkında [tarih] [saat] tarihinde "
                "[yer/çevrim içi] bir toplantı yapmak istiyoruz. Uygunluğunuzu bildirirseniz sevinirim.\n\n"
                "Saygılarımla,\n[Adınız]",
    "genel": "Konu: [Konu]\n\nSayın [Alıcının adı],\n\n[Mesajınızın ana cümlesi.] [Gerekirse ek bilgi.]\n\n"
             "Bilginize sunar, iyi çalışmalar dilerim.\n\nSaygılarımla,\n[Adınız]",
}
_EMAIL_KIND = [("izin", r"izin|rapor|tatil"), ("özür", r"özür|gecikme|geciktir|kusura"),
               ("teşekkür", r"teşekkür"), ("toplantı", r"toplantı|görüşme|davet")]

_JOKE = re.compile(r"\b(şaka|fıkra|espri|bilmece|beni güldür|güldür beni)\w*")
_POEM = re.compile(r"\b(şiir|tekerleme|manzume)\w*")
_MOTIVE = re.compile(r"\b(motivasyon|moral ver|moralimi düzelt|beni motive)\w*")
_EMAIL = re.compile(r"\b(e-?posta|mail|dilekçe|duyuru)\w*\s+(\w+\s+)?(yaz|hazırla|oluştur)\w*")
_TRANSFORM = re.compile(
    r"\b(ingilizce|türkçe|almanca|fransızca|arapça|rusça|ispanyolca|italyanca)\w*\s+(çevir|tercüme)\w*"
    r"|\b(çevir|tercüme et|özetle|kısalt|sadeleştir)\w*\s*:"
    r"|\b(bunu|şunu|metni|cümleyi|yazıyı|paragrafı)\s+(çevir|tercüme et|özetle|kısalt|sadeleştir|resmileştir)\w*"
    r"|\b(özetler misin|kısaltır mısın|sadeleştirir misin|çevirir misin)\b"
    r"|\b(metni|yazıyı|cümleyi|bunu|şunu|imlasını|yazımını|imla hatalarını|yazım hatalarını)\s+düzelt\w*"
)
_TECH = re.compile(r"\b[a-zçğıöşü]{2,6}-?\s?\d{2,5}\b|hata|konnektör|mysoft|fatura|e-?imza|şifre|fiyat|ücret|kaç tl")
_TECH_HINT = "\n\nTeknik kısım için sorunu ayrıca yazarsanız bilgi bankasında bakarım."


def is_free_task(text: str) -> bool:
    t = norm(text)
    return any(p.search(t) for p in (_JOKE, _POEM, _MOTIVE, _EMAIL, _TRANSFORM))


SUMMARY_DECLINED = ("Özetlemede henüz yeterince iyi değilim: denemelerde anlamı bozabildim, o yüzden yapmıyorum. "
                    "Çeviri ve yazım düzeltmede yardımcı olabilirim.")
NEED_TEXT = "Hangi metni istediğinizi de yazar mısınız? Örnek: \"şunu ingilizceye çevir: ...\" ya da \"metni düzelt: ...\""
_SUMMARY = re.compile(r"\b(özet|kısalt|sadeleştir)\w*")


def has_text(text: str) -> bool:
    """Üzerinde çalışılacak metin bu mesajda verilmiş mi ("...: metin")?"""
    _, sep, rest = text.partition(":")
    return bool(sep) and len(rest.split()) >= 2


def respond(text: str, has_previous: bool = False) -> tuple[str, str | None]:
    """("fixed", hazır_cevap) ya da ("llm", None: model dar talimatla çalışsın).
    has_previous: konuşmada önceki bir cevap var mı ("bunu çevir" ona gönderme yapabilir)."""
    t = norm(text)
    if _TRANSFORM.search(t):
        if _SUMMARY.search(t):
            return "fixed", SUMMARY_DECLINED      # ölçüldü: 3B model özette anlamı bozdu
        if not (has_text(text) or (has_previous and re.search(r"\b(bunu|şunu)\b", t))):
            return "fixed", NEED_TEXT             # metin yoksa model talimatı tekrar ediyor (ölçüldü)
        return "llm", None
    hint = _TECH_HINT if _TECH.search(t) else ""
    if _EMAIL.search(t):
        kind = next((k for k, pat in _EMAIL_KIND if re.search(pat, t)), "genel")
        return "fixed", ("Şablonu hazırladım, [köşeli parantez] içlerini doldurmanız yeterli:\n\n"
                         + EMAILS[kind] + hint)
    if _POEM.search(t):
        return "fixed", random.choice(POEMS) + hint
    if _MOTIVE.search(t):
        return "fixed", random.choice(MOTIVATION) + hint
    return "fixed", random.choice(JOKES) + hint
