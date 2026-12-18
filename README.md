# Akıllı Kene Tuzağı (TickTrap)

Nesnelerin İnterneti (IoT) dersi projesi — **Cumhuriyet Üniversitesi, Bilgisayar Mühendisliği, 2026–2027**.

**Hazırlayanlar:** Oğuz Yılmaz, Sadettin Göksu

---

## Proje Özeti

**Akıllı Kene Tuzağı**, **ESP32-S3-WROOM-1 N16R8 (16 MB Flash, 8 MB OPI PSRAM) + OV5640 Kamera**, **DS18B20 sıcaklık sensörü**, **AOD4184 MOSFET termostat devresi** ve **SG90 servo ayırıcı kapı** kullanarak keneleri diğer canlılardan ayıran otonom bir IoT tuzak sistemidir.

- **Kene (`tick`):** Ayırıcı servo kapı **Tuzak** kanalını açar (`Farklı Canlı / Bypass` yolu kapatılır).
- **Farklı Canlı (`not_tick`):** Ayırıcı servo kapı **Tuzak** kanalını kapatır, canlıyı zarar vermeden **Tahliye (Bypass)** çıkışına yönlendirir.
- **Termal Kontrol:** DS18B20 sensörü ile `37.0 °C` vücut ısısı taklidi (`45.0 °C` acil güvenlik kesmesi) ve LED/MOSFET durum gösterimi.

---

## Depo Yapısı

```text
.
├── kene_tuzagi/                  # Edge Impulse tabanlı bağımsız ESP32-S3-CAM Arduino yazılımı
│   └── kene_tuzagi.ino           #   ESP32 üzerinde doğrudan sınıflandırma + SG90 + DS18B20 + LED
└── TickTrap/                     # Tam IoT mimarisi: Yerel Edge AI, Web Konsol, MQTT & Dashboard
    ├── firmware/                 #   ESP32-S3 tam firmware (config.h, esp32_s3_ticktrap.ino)
    │   └── camera_test/          #   OV5640 USB-UART (921600 baud) + HTTP test firmware'i
    ├── edge_ai/                  #   PyTorch MobileNetV2 + 40x40 CoordinateFomoFPN odak motoru
    │   ├── detector_engine.py    #   Çoklu canlı + 360° kuşatma + koordinat olasılık motoru
    │   ├── coord_fpn_model.py    #   40x40 koordinat olasılık ağı mimarisi
    │   ├── train_model.py        #   Sınıflandırıcı eğitim betiği (1.040 gerçek görsel)
    │   ├── train_coord_detector.py # Çoklu canlı (3-5 hedef) koordinat ağı eğitim betiği
    │   ├── local_test_server.py  #   FastAPI yerel test & USB kamera konsol sunucusu (:8090)
    │   ├── usb_camera_bridge.py  #   ESP32-S3 COM7 seri port kamera köprüsü
    │   └── static/app_ui.html    #   Minimal karanlık stüdyo web konsolu
    ├── dashboard/                #   React + Vite gerçek zamanlı MQTT kontrol paneli
    ├── mqtt/                     #   Mosquitto yapılandırması ve topic sözleşmesi
    ├── simulator/                #   Donanımsız MQTT donanım simülatörü
    └── docs/ & tests/            #   Veri seti rehberi ve sistem doğrulama senaryoları
```

---

## Hızlı Kurulum

### 1. Bağımsız ESP32-S3 Firmware (`kene_tuzagi/kene_tuzagi.ino`)
1. Arduino IDE 2.x kart ayarları: **ESP32S3 Dev Module**, Flash: **16 MB**, PSRAM: **OPI PSRAM**, Partition Scheme: **Huge APP**.
2. Edge Impulse projesinden **Arduino library** (`Kene_tuzagi_inferencing.h`) paketini ve `OneWire`, `DallasTemperature` kütüphanelerini kurun.
3. `kene_tuzagi/kene_tuzagi.ino` dosyasını `USB-UART` portundan yükleyin.

### 2. Yerel Yapay Zekâ ve Web Konsolu (`TickTrap/edge_ai/`)
> Not: `.pth` model ağırlıkları ve ham `dataset/` klasörü depo boyutunu temiz tutmak için `.gitignore` ile hariç tutulmuştur.

```bash
# 1. Veri setini indirip modeli eğitmek için:
python TickTrap/edge_ai/expand_dataset.py
python TickTrap/edge_ai/train_model.py
python TickTrap/edge_ai/train_coord_detector.py

# 2. Yerel Web & USB Kamera Konsolunu başlatmak için:
python TickTrap/edge_ai/local_test_server.py
# Tarayıcıdan açın: http://127.0.0.1:8090
```
