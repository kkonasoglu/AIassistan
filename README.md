# Teknik Destek Asistanı Dinyo

Ofis içi yerel ağda (LAN) çalışan, tamamen offline, bilgi bankalı yapay zeka asistanı.
Python + FastAPI + sade HTML/JS arayüz. Dışarıya veri göndermez.

## Docker ile çalıştırma (önerilen: Windows / Linux / Mac aynı)
Python, Ollama ve modeller kurmak gerekmez; yalnızca Docker (Windows'ta Docker Desktop) yeterli.
1. `docker-baslat.bat` (Windows) ya da `docker compose up -d --build` (her yerde). İlk seferde yaklaşık 3 GB model iner.
2. `https://localhost:8443` (ağdan `https://<sunucu-ip>:8443`). İlk girişte sertifika uyarısı: "Gelişmiş > Devam et".
3. Bilgisayar/Docker yeniden başlayınca kendiliğinden kalkar (`restart: unless-stopped`; Windows'ta Docker Desktop'ta
   "Oturum açınca başlat" açık olmalı). Durdurmak: `docker compose down` (veri silinmez).
4. Yedek: `docker-yedekle.bat` → `yedek\ofis-data-TARIH.tar.gz` (veritabanı, bilgi bankası, sertifika; modeller hariç).
   Geri yükleme: `docker-geri-yukle.bat yedek\DOSYA.tar.gz`.
5. Ağdaki diğer cihazlar bağlanamıyorsa: yönetici PowerShell'de yukarıdaki güvenlik duvarı komutunu çalıştırın (port 8443). Hâlâ olmuyorsa modemde "AP/istemci yalıtımı" açık olabilir.
6. Şifre unutulursa (admin dahil): `docker-sifre-sifirla.bat KULLANICI_ADI` (adsız çalıştırınca kullanıcıları listeler). Geçici şifre ekrana yazılır, girişten sonra değiştirin.
7. Başka port: `OFIS_PORT=9443 docker compose up -d`. Native sunucu (aşağıdaki bölüm) 8443'ü tutuyorsa önce onu kapatın ya da farklı port kullanın.
8. Güncelleme: kodu çekip `docker compose up -d --build`. Veri `ofis-data` biriminde kalır.
Not: tüm ayarlar `OFIS_...` ortam değişkenleriyle (docker-compose.yml `environment`) verilir. Ses/konuşma modelleri ilk kullanımda indirilir (internet gerekir).

## Çalıştırma (Docker'sız, yalnızca Windows)
1. İlk kurulumda (veya klasörü yeni bilgisayara kopyalayınca): `powershell -ExecutionPolicy Bypass -File setup.ps1`
2. Ollama kurulu olmalı: `ollama pull qwen2.5:3b` ve `ollama pull bge-m3`
3. `Ofis Asistanı.bat` (sunucuyu başlatır, tarayıcıyı açar) veya `start_server.bat` (sunucu penceresi görünür)
4. Diğer bilgisayarlar için (yönetici PowerShell, bir kez):
   `New-NetFirewallRule -DisplayName "Ofis Asistani" -Direction Inbound -Protocol TCP -LocalPort 8443 -Action Allow -Profile Any -RemoteAddress LocalSubnet`
   (Ağınız Windows'ta "Genel/Public" görünüyorsa `-Profile Private` işe yaramaz; `Any` + `LocalSubnet` yalnızca aynı yerel ağdan erişime izin verir.)
5. Ağdaki bilgisayarlardan `https://<sunucu-ip>:8443` (ilk girişte sertifika uyarısı: kendi imzalı sertifika).
   Sunucunun IP'si değişirse: `.venv\Scripts\python.exe -m scripts.make_cert --force`

## Nasıl çalışır
- **Dinyo (karakter):** sohbetin üstünde robot gibi iki neon mavisi yuvarlak var. Fareyi ve **yazdığınız yeri** izler, göz kırpar; düşünürken sağa sola tarar, cevap verirken ritimle atar, çözümü bulunca gülen kemer şekline gelir, bulamayınca biri küçülür, hata olunca sönükleşir, mikrofon açıkken büyür. **Gözlere dokununca** gözler mutlu kısılır ve tema rengi değişir (mavi, yeşil, mor, pembe, turuncu, sarı; tercih tarayıcıda hatırlanır). Kullanıcıya **gerçek adıyla** seslenir ("Buldum Kerem!", "Merhaba Kerem!"): ad ilk kurulumda, ilk girişte sorulan pencerede, sağ üstteki adın üzerine tıklayınca ya da admin panelinde "Adı değiştir" ile girilir; hiç girilmezse kullanıcı adıyla seslenir. Arayüz siyah temadır; sol üstteki ☰ sohbet listesini açıp kapatır. Kod: `app/static/dinyo.js`.
- Bilgi, sistemin **kendi veritabanında** durur (`data/vectorstore`, ChromaDB). Klasöre dosya konmaz;
  kayıtları yalnızca adminler ekler/düzenler/siler: sohbet ekranında **Bilgi bankası** düğmesi
  (`/knowledge.html`). Silme gizlemedir, "Silinenleri göster" ile geri alınır. **JSON dışa aktar** yedek
  ve taşıma içindir. **Arama testi** gerçek bir cümlenin hangi kayıtla ve hangi mesafeyle eşleştiğini gösterir.
- Soru gelince: hata kodu varsa birebir eşleşme, yoksa anlamsal arama. Alakalı kayıt **anında kart olarak,
  birebir** gösterilir; üstüne kısa bir not eklenir (varsayılan hazır şablon, `OFIS_NOTE_MODE=llm` ile model).
- **Sohbetten öğrenme (yalnızca admin):** Admin sohbette bilgiyi anlatıp "bunu kaydet" der (ya da önce anlatır,
  sonra sadece "kaydet" yazar). Sistem metni başlık + numaralı adımlara böler, önizleme gösterir; admin "kaydet"
  (veya "evet") deyince bilgi bankasına eklenir, "iptal" derse atılır, kaydetmeden önce "başlık: yeni başlık"
  ile başlığı düzeltebilir. Standart kullanıcı "kaydet" derse yetki uyarısı alır, hiçbir şey kaydedilmez.
  Model metni yeniden yazmaz, yalnızca bölme noktalarını söyler; çıktıdan bölme işaretleri çıkarılınca özgün
  metin aynen elde edilmiyorsa (kelime eklenmiş/atılmış/değişmişse) reddedilip kural tabanlı düzenlemeye dönülür.
  `OFIS_LEARN_CONFIRM=false` önizlemeyi kapatır (önerilmez).
- **Bas-konuş:** Sohbet ekranında **F8** tuşunu (veya 🎙 düğmesini) basılı tutup konuşun, bırakınca ses sunucuda
  (faster-whisper, CPU, çevrimdışı) yazıya çevrilir ve gönderilir. Ses geçici dosyada çözülür ve hemen silinir,
  hiçbir yere gönderilmez. Mikrofon için sayfa `https://` ile açılmalı. Model (`small`, ~460 MB) ilk kullanımda
  indirilir (internet gerekir) ve `data/models` altına kaydedilir. Ayarlar: `OFIS_STT_MODEL` (base: daha hızlı,
  medium: daha doğru), `OFIS_STT_HOTWORDS` (alan terimleri). Sesle de "bunu kaydet" denebilir; yetki ve onay akışı aynıdır.
- **İnternet araması (otomatik):** Bilgi bankasında alakalı kayıt yoksa asistan **sormadan** DuckDuckGo'da arar ve sonuçları (başlık, özet, bağlantı) **birebir, "İnternet sonucu" etiketli kartlar** olarak gösterir ("Bilgi bankasında kayıt bulamadım, internette baktım"). Model özetlemez, uydurmaz. Dışarı yalnızca o soru cümlesi gider (e-posta ve uzun sayılar silinir); bilgi bankası, sohbet geçmişi ve kullanıcı adı gitmez. Selamlaşma, komutlar, şakalar ve "3. adımı yaz" gibi devam soruları aramaya gitmez. Önce sorsun isteniyorsa: `OFIS_WEB_AUTO=false`. Tamamen offline için: `OFIS_WEB_SEARCH=false`.
- **Linkler yerine cevap:** "dolar kaç tl", "100 euro kaç lira" gibi kur soruları TCMB'nin resmi kur dosyasından doğrudan rakamla cevaplanır (soru dışarı gitmez, 30 dk önbellek). Diğer internet sorularında model sonuçlardan 1-2 cümlelik cevap çıkarır; cevaptaki her rakam sonuçlarda geçmiyorsa cevap atılır ve yalnızca kaynak kartları gösterilir. Kapatmak için: `OFIS_WEB_ANSWER=false`.
- **Altın ve hava durumu:** "altın kaç tl", "2 çeyrek ne kadar", "gümüş kaç tl" sorularına piyasa verisinden (Truncgil Finans, resmi değil, 10 dk önbellek) rakamla cevap verilir; gram fiyatı ons x TCMB dolar kuruyla karşılaştırılır, %8'den fazla sapmada gösterilmez. "istanbul'da hava nasıl", "yarın ankara'da yağmur var mı" sorularına Open-Meteo'dan (şu an, bugün, yarın) cevap verilir; dışarı yalnızca şehir adı gider. Şehir söylenmezse `OFIS_WEATHER_CITY` (varsayılan İstanbul). "klima hava vermiyor" gibi destek soruları hava sayılmaz.
- **Sesli yanıt (Türkçe kadın ve erkek ses):** Cevap bitince Dinyo onu sesli okur (not, kayıt başlığı ve adımlar; internet sonuçları ve onay bekleyen taslaklar okunmaz). Ses sunucuda üretilir (Supertonic 3, CPU, çevrimdışı), her bilgisayarda aynı sesler çıkar; kadın/erkek seçimi ⚙ penceresinde. Alttaki **Sesli yanıt** kutusu otomatik okumayı açar/kapatır (tercih hatırlanır); her cevaptaki **🔊** düğmesi tek tek okutur/durdurur. Yeni soru sorunca, yazmaya ya da konuşmaya başlayınca asistan susar. Okurken Dinyo'nun yuvarlakları konuşur gibi atar. Ses modeli ilk kullanımda indirilir (internet gerekir) ve `data/models/supertonic-3` altına kaydedilir. Ayarlar: `OFIS_TTS_ENABLED=false` (kapatır), `OFIS_TTS_SPEED` (hız; büyük = hızlı), `OFIS_TTS_VOICE_MALE` (M1-M5), `OFIS_TTS_VOICE_FEMALE` (F1-F5). Ses lisansı için NOTLAR.md'ye bakın.
- **Emirleri anlar:** "merhaba de", "selam söyle", "de ki kolay gelsin", "şunu söyle: ..." dendiğinde Dinyo söylenen şeyi söyler; "sen kimsin", "adımı söyle", "ne yapabilirsin", "yardım et", "saat kaç", "bugün günlerden ne", "tekrar et" gibi küçük istekleri de yerine getirir. Bunlar kodla (model gerekmeden, anında) çözülür; "bunu yapamam" ya da "kayıt bulamadım" denmez. Belirsiz biçimler ("X de", "X yaz") yalnızca bilgi bankasında eşleşme yokken komut sayılır, destek soruları ve "3. adımı tekrar yaz" gibi devam soruları karışmaz. Kod: `app/services/commands.py`.
- Alakalı kayıt yoksa ve arama kapalı/sonuçsuzsa model kendi bilgisinden cevap **uydurmaz**: "kayıt bulamadım" der.
  Selamlaşma/teşekkür ve "3. adımı tekrar yaz" gibi devam soruları kodla anında cevaplanır.
- Hesaplar SQLite'ta (argon2), roller `admin`/`user`, en az 1 aktif admin kuralı. Sohbetler kullanıcıya özeldir.

> Devam notları, kararlar ve yol haritası: [NOTLAR.md](NOTLAR.md)

## Klasörler
- `app/api/` HTTP uç noktaları, `app/services/` iş mantığı, `app/db/` SQLite, `app/static/` arayüz
- `data/` tüm çalışma verisi (veritabanı, vektör deposu, sertifika): taşırken bu klasör de gider
- `tests/` otomatik testler: `.venv\Scripts\python.exe -m unittest discover -s tests -t .` (`-t .` şart)
- `scripts/` yardımcı betikler (`seed_example`: örnek kayıtları yükler, `make_cert`)

## Ayarlar
`.env` dosyasıyla değişir (öneki `OFIS_`), örnek: `OFIS_LLM_MODEL=qwen2.5:7b`, `OFIS_PORT=9443`.
Tüm ayarlar `app/core/config.py` içinde.
