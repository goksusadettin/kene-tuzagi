# Kene Tespiti İçin Görsel Veri Toplama ve Edge Impulse Eğitim Rehberi

ESP32-S3 üzerindeki OV2640 kameranın gerçek zamanlı `tick` (kene) ve `not_tick` (kene değil) sınıflandırması yapabilmesi için iki aşamalı bir veri stratejisi önerilir: **1) Açık kaynak veri setleriyle temel eğitim**, **2) Kendi tuzak düzeneğinizden alınan görüntülerle ince ayar (fine-tuning)**.

---

## 1. Hazır Açık Kaynak Kene Görsel Veri Setleri (Hemen İndirilebilir)

İnternetten yasal ve etiketlenmiş kene görselleri indirebileceğiniz en verimli kaynaklar:

1. **Roboflow Universe (En Hızlı Başlangıç)**
   - Arama terimleri: `tick detection`, `Ixodes ricinus`, `ticks classification`
   - Yüzlerce etiketli kene fotoğrafını doğrudan klasörlenmiş JPEG (`Classification` veya `YOLOv8` formatında) olarak ücretsiz indirebilirsiniz.
   - Edge Impulse ile doğrudan entegrasyonu da vardır.

2. **Zenodo (Akademik & Doğrulanmış Veri Setleri)**
   - **ITICK Veri Seti:** *Hyalomma* ve *Rhipicephalus* (Türkiye'de KKKA vektörü olarak sık görülen cinsler dahil) kene görselleri ve kontrol nesneleri içerir.
   - **Swedish Veterinary Agency (SVA) Tick Dataset:** CC-BY 4.0 lisanslı binlerce doğrulanmış kene fotoğrafı `.zip` arşivi olarak sunulmaktadır.
   - Arama: https://zenodo.org üzerinde `"tick image dataset"` veya `"Ixodes dataset"`.

3. **GBIF & iNaturalist Open Data (Geniş Çeşitlilik)**
   - https://www.gbif.org üzerinden **Ixodida** (keneler takımı) seçilip `Media type = StillImage` ve `Basis of record = HumanObservation (Research Grade)` filtrelendiğinde binlerce uzman onaylı kene fotoğrafının URL listesi CSV olarak indirilebilir.
   - `not_tick` sınıfı için aynı yöntemle karınca (*Formicidae*), küçük örümcek (*Araneae*), yaprak kırıntısı ve toprak/toz fotoğrafları indirilebilir.

4. **Kaggle**
   - Arama terimleri: `"tick detection"`, `"ectoparasites"`, `"arachnid classification"`.

---

## 2. Neden Kendi Kameranızdan da Veri Toplamalısınız? (Domain Gap)

İnternetteki fotoğrafların çoğu telefon makro kamerası veya mikroskopla çekilmiştir. Oysa **TickTrap** düzeneğinde:
- Kamera sabit bir mesafeden tünelin/haznenin içine bakar,
- Aydınlatma sabittir (LED vb.),
- Sensör **OV2640**'tır (belirli renk/kontrast karakteristiği vardır).

Yalnızca internet fotoğraflarıyla eğitilen bir model, gerçek tuzak aydınlatmasında yanılabilir. En yüksek doğruluk için:
1. ESP32-S3 firmware içindeki `http://<ESP32_IP>/capture` uç noktasını kullanarak tuzak içinden **gerçek arka plan** (`not_tick`: boş zemin, toz, yaprak parçası, karınca, böcek, susam/çörekotu boyutunda sahte test cisimleri) görüntüleri kaydedin.
2. Güvenli şekilde (ölü numune, reçine içi numune veya gerçek boyutlu yüksek çözünürlüklü baskı/maket ile başlangıç testi; gerçek kene ile çalışılacaksa **biyogüvenlik/eldiven/pens kurallarına** uyarak) OV2640 kameradan görüntüler alın.

---

## 3. Önerilen Sınıf Yapısı (Edge Impulse İçin)

Model çıktısı MQTT sözleşmemizle (`tick` / `not_tick`) birebir eşleşmelidir:

| Sınıf Etiketi | İçermesi Gereken Görseller | Önerilen Minimum Adet |
|---|---|---|
| `tick` | Farklı açı ve boyutlarda keneler (aç ve tok formda, tuzak zemini üzerinde) | 300 – 500+ görsel |
| `not_tick` | Boş tuzak zemini (%30), benzer boyutlu böcek/karınca/örümcek (%40), toz/toprak/bitki kırıntısı/gölge (%30) | 400 – 600+ görsel |

> **İpucu:** Boş zemin fotoğraflarını mutlaka `not_tick` sınıfına dahil edin! Aksi halde tünel boşken kamera rastgele gölgeleri kene sanabilir (False Positive).

---

## 4. Edge Impulse'tan ESP32-S3 Firmware'e Aktarım Adımları

1. https://studio.edgeimpulse.com üzerinde ücretsiz proje açın.
2. Görselleri `tick` ve `not_tick` etiketleriyle yükleyin (%80 Train / %20 Test).
3. **Impulse Design:**
   - Image data: `96x96` (hızlı) veya `160x160` (ESP32-S3 N16R8'de 8MB OPI PSRAM olduğu için rahatlıkla çalışır).
   - Processing block: `Image` (RGB veya Grayscale).
   - Learning block: `Transfer Learning (Images)` → **MobileNetV2 96x96 0.35** veya **FOMO**.
4. **Deployment:**
   - `Arduino library` seçin, **Quantized (int8)** ve **Enable EON Compiler** işaretli olarak `.zip` indirin.
5. Arduino IDE'de `Sketch -> Include Library -> Add .ZIP Library...` ile ekleyin.
6. `firmware/config.h` dosyasında `#define USE_EDGE_IMPULSE 1` yapıp kütüphane başlık dosyanızın adını girin (`firmware/esp32_s3_ticktrap.ino` içindeki `runTickInference()` fonksiyonu bu entegrasyon için hazır bırakılmıştır).
