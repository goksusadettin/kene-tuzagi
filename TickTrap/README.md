# TickTrap – Otomatik IoT Kene Tespit ve Yakalama Sistemi

**TickTrap**, ESP32-S3 N16R8 mikrodenetleyicisi, OV2640 kamera, DS18B20 sıcaklık sensörü, AOD4184 MOSFET ısıtıcı kontrolü, SG90 servo motorlu çift kapı mekanizması, yerel Mosquitto MQTT altyapısı, Node.js donanım simülatörü ve React tabanlı gerçek zamanlı web kontrol panelinden oluşan uçtan uca bir IoT otomasyon sistemidir.

Fiziksel donanım elinizde olmadan bilgisayar ortamında **Mosquitto + Simülatör + Dashboard** üçlüsüyle tüm senaryoları birebir çalıştırabilir, donanım geldiğinde aynı MQTT protokol sözleşmesiyle doğrudan **ESP32-S3** kartına geçebilirsiniz.

---

## 1. Sabit Donanım Mimarisi

| Donanım | Model / Görev | GPIO |
|---|---|---|
| Mikrodenetleyici | ESP32-S3 N16R8 (16 MB Flash, 8 MB OPI PSRAM) | — |
| Kamera | OV2640 (`CAMERA_MODEL_ESP32S3_EYE` düzeni) | Kartın dahili DVP kamera pinleri |
| Sıcaklık Sensörü | DS18B20 (37°C hedef, 45°C güvenlik kesmesi) | `GPIO 1` |
| Isıtıcı Sürücü | AOD4184 MOSFET | `GPIO 2` |
| Kapı Servosu | SG90 (90° Kapalı, 0° 1. Kapı, 180° 2. Kapı) | `GPIO 21` |

---

## 2. Proje Klasör Yapısı

```text
TickTrap/
├── mqtt/                  # Mosquitto yapılandırması (1883 TCP + 9001 WS) ve topic sözleşmesi
│   ├── mosquitto.conf
│   ├── topics.md
│   └── README.md
├── simulator/             # Donanım yokken tüm sistemi taklit eden Node.js MQTT simülatörü
│   ├── src/
│   ├── test/              # Birim testleri + Canlı Mosquitto uçtan uca entegrasyon testi
│   ├── package.json
│   └── README.md
├── dashboard/             # React + Vite + Tailwind CSS gerçek zamanlı koyu tema kontrol paneli
│   ├── src/
│   ├── package.json
│   └── README.md
├── firmware/              # Arduino IDE uyumlu ESP32-S3 N16R8 firmware ve MJPEG sunucusu
│   ├── esp32_s3_ticktrap.ino
│   ├── config.h
│   ├── camera_pins.h
│   ├── camera_server.h
│   └── README.md
├── tests/                 # MQTT testleri, hata matrisi ve donanım entegrasyon kontrol listesi
│   ├── mqtt-tests.md
│   ├── scenario-tests.md
│   └── system-checklist.md
├── docs/
│   └── dataset-guide.md   # Kene görsel veri toplama ve Edge Impulse model eğitim rehberi
└── scripts/               # Broker başlatma ve ZIP paketleme betikleri
```

---

## 3. Hızlı Başlangıç (Donanım Olmadan Çalıştırma Sırası)

Üç ayrı terminal penceresi açarak aşağıdaki sırayla başlatın:

### Adım 1 – Mosquitto MQTT Broker'ı Başlatın (Terminal 1)

**Windows (PowerShell):**
```powershell
# Varsayılan arka plan Mosquitto servisi 1883 portunu tutuyorsa önce durdurun:
Stop-Service mosquitto -ErrorAction SilentlyContinue

# TickTrap yapılandırmasıyla (TCP 1883 + WebSocket 9001) başlatın:
& "C:\Program Files\mosquitto\mosquitto.exe" -c .\mqtt\mosquitto.conf -v
```

**Linux:**
```bash
sudo systemctl stop mosquitto
mosquitto -c ./mqtt/mosquitto.conf -v
```

### Adım 2 – Node.js Simülatörünü Başlatın (Terminal 2)

```bash
cd simulator
npm install
npm start
```

### Adım 3 – React Dashboard'u Başlatın (Terminal 3)

```bash
cd dashboard
npm install
npm run dev
```

### Adım 4 – Tarayıcıdan İzleyin ve Test Edin

1. Tarayıcıdan **`http://localhost:5173`** adresini açın.
2. Üst panelde **MQTT Bağlı** ve **ESP32-S3 (Simülatör Aktif)** rozetlerini, ayrıca her 3 saniyede bir güncellenen 36.5°C–37.8°C sıcaklığı izleyin.
3. Simülatör terminalinde:
   - **`t`** tuşuna basın → **KENE** kararı üretilir, **yalnızca 1. Kapı** açılır, bekler ve kapanır.
   - **`n`** tuşuna basın → **KENE DEĞİL** kararı üretilir, **önce 1. Kapı** açılıp kapanır, **ardından 2. Kapı** açılıp kapanır.
   - **`h`** tuşuna basın → **45°C üzeri güvenlik kesmesi** tetiklenir, ısıtıcı kapatılır ve Dashboard kırmızı alarm verir.
   - **`e`** tuşuna basın → **DS18B20 sensör hatası** simüle edilir.
   - **`q`** tuşuna basın → Zamanlayıcılar temizlenir ve güvenli çıkış yapılır.

---

## 4. Otomatik Testleri Çalıştırma

```bash
# Simülatör birim testleri + Canlı Mosquitto entegrasyon testi
cd simulator
npm test

# Dashboard doğrulayıcı ve React bileşen testleri
cd ../dashboard
npm test
```
