# TickTrap – ESP32-S3 N16R8 Firmware İskeleti

Bu klasör, fiziksel **ESP32-S3 N16R8 + OV2640 Kameralı Geliştirme Kartı** elinize ulaştığında Arduino IDE ile derleyip yükleyebileceğiniz donanım yazılımını içerir.

> **Şeffaflık Notu:** Geliştirme bilgisayarında fiziksel ESP32-S3 kartı ve Arduino araç zinciri bulunmadığından bu firmware kodu donanım üzerinde henüz derlenip çalıştırılmamıştır. Donanım geldiğinde `tests/system-checklist.md` içindeki adımlarla doğrulanmalıdır.

---

## 1. Sabit Donanım ve Pin Bağlantıları

| Bileşen | Model | ESP32-S3 Pini | Bağlantı Notu |
|---|---|---|---|
| Mikrodenetleyici | ESP32-S3 N16R8 | — | 16 MB Flash, 8 MB OPI PSRAM |
| Kamera | OV2640 | Dahili DVP (`camera_pins.h`) | `CAMERA_MODEL_ESP32S3_EYE` uyumlu pinler |
| Sıcaklık Sensörü | DS18B20 | **GPIO 1** | DATA ile 3.3V arasına `4.7 kΩ` pull-up direnci bağlayın |
| Isıtıcı Sürücü | AOD4184 MOSFET | **GPIO 2** | Gate sinyali (`LOW` = Kapalı, `HIGH` = Açık). Gate-GND arasına `10 kΩ` pull-down önerilir |
| Kapı Servosu | SG90 | **GPIO 21** | Harici regüleli 5V besleme kullanın, GND hatlarını ESP32 ile birleştirin |

### Tek Servo ile Çift Kapı Yönetimi (Seçenek A)
Donanım listesinde GPIO 21 üzerinde tek bir SG90 bulunduğundan, iki mantıksal kapı açı bölgeleriyle kontrol edilir (`config.h` içinden kalibre edilebilir):
- **Nötr / Her İki Kapı Kapalı:** `90°`
- **1. Kapı Açık (Tuzak / Yönlendirme):** `0°`
- **2. Kapı Açık (Çıkış / Bypass):** `180°`

> **Donanım Sınırı Notu:** Standart SG90 açık çevrim (geri bildirimsiz) bir servodur; fiziksel sıkışmayı elektriksel olarak raporlamaz. Firmware içinde durum makinesi zaman aşımı koruması (`GATE_STATE_WATCHDOG_MS`) uygulanmıştır.

---

## 2. Gerekli Arduino IDE Kurulumu ve Kütüphane Sürümleri

### Kart Yöneticisi (Boards Manager)
- **esp32 by Espressif Systems:** `v3.0.7` veya `v3.1.x` (`esp_camera` ve `esp_http_server` çekirdekle birlikte gelir)

### Kütüphane Yöneticisi (Library Manager)
| Kütüphane | Yazar | Önerilen Sürüm |
|---|---|---|
| `PubSubClient` | Nick O'Leary | `2.8.0` |
| `ArduinoJson` | Benoit Blanchon | `7.2.x` veya `7.3.x` |
| `OneWire` | Jim Studt / Paul Stoffregen | `2.3.8` |
| `DallasTemperature` | Miles Burton | `3.9.0` veya `3.11.0` |
| `ESP32Servo` | Kevin Harrington, John K. Bennett | `3.0.5` |

### Arduino IDE Kart (Tools) Ayarları
- **Board:** `ESP32S3 Dev Module`
- **Flash Size:** `16MB (128Mb)`
- **PSRAM:** `OPI PSRAM` *(Kamera arabelleği için zorunludur!)*
- **Partition Scheme:** `Huge APP (3MB No OTA/1MB SPIFFS)` veya `8M with spiffs`

---

## 3. Dosya Açıklamaları

- `esp32_s3_ticktrap.ino` – Bloklamayan Wi-Fi/MQTT istemcisi, FreeRTOS yüksek öncelikli DS18B20/MOSFET termal güvenlik görevi, `millis()` tabanlı servo durum makinesi ve Edge Impulse `runTickInference()` entegrasyon noktası.
- `config.h` – Wi-Fi/MQTT ayarları, sabit GPIO pinleri, 6 MQTT topic sabiti, 37°C histerezis ve 45°C güvenlik eşikleri.
- `camera_pins.h` – Robolink ESP32-S3 N16R8 OV2640 kamera kartı pin tanımları ve GPIO 1/2/21 çakışma önleyici `static_assert` kontrolleri.
- `camera_server.h` – Dashboard'un `CameraCard` bileşenine canlı MJPEG akışı sağlayan HTTP sunucusu (`http://<ESP32_IP>:81/stream`, `/capture`, `/health`).
