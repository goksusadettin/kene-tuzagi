# TickTrap – Donanım Geldiğinde Uygulanacak Entegrasyon Kontrol Listesi

Simülasyon ortamında doğrulanan yazılım altyapısını gerçek **ESP32-S3 N16R8 + OV2640** donanımına aktarırken aşağıdaki adımları sırasıyla uygulayın.

---

## Aşama 1: Elektriksel ve Pin Doğrulaması (Güç Vermeden Önce)

- [ ] **Kart Pin Kontrolü:** Satın alınan *Robolink ESP32-S3 N16R8 OV2640* kartının üzerindeki pin yazılarını `firmware/camera_pins.h` (`CAMERA_MODEL_ESP32S3_EYE`) ile karşılaştırın.
- [ ] **DS18B20 (GPIO 1):**
  - VCC → `3.3V`, GND → `GND`, DATA → `GPIO 1`
  - DATA ile `3.3V` arasına **4.7 kΩ** pull-up direnci bağlandığını multimetre ile doğrulayın.
- [ ] **AOD4184 MOSFET (GPIO 2):**
  - Gate → `GPIO 2` (Gate ile GND arasına **10 kΩ** pull-down direnci bağlı olmalı ki kart resetlenirken ısıtıcı açılmasın).
  - Isıtıcı ped güç kaynağı akım kapasitesinin yeterli olduğunu doğrulayın.
- [ ] **SG90 Servo (GPIO 21):**
  - Sinyal (Turuncu/Sarı) → `GPIO 21`.
  - Servo 5V beslemesini ESP32'nin zayıf 3.3V regülatöründen **almayın**; harici 5V kaynağından besleyin ve **GND hatlarını ortaklayın**.
  - Servo kolunu (horn) mekanik kapılara takmadan önce boşta `90°` nötr kalibrasyonunu yapın.

---

## Aşama 2: Firmware Yapılandırma ve Yükleme

- [ ] `firmware/config.h` içinde `WIFI_SSID`, `WIFI_PASSWORD` ve bilgisayarınızın yerel IP adresini (`MQTT_BROKER_HOST`) güncelleyin.
- [ ] Arduino IDE'de `Board: ESP32S3 Dev Module`, `Flash Size: 16MB`, `PSRAM: OPI PSRAM` seçin.
- [ ] Kodu yükleyin ve `115200 baud` Seri Port Ekranı'nı açın.
- [ ] Seri ekranda `[KAMERA] OV2640 basariyla baslatildi` ve `[MQTT] Broker'a baglaniliyor... BAGLANDI` satırlarını görün.

---

## Aşama 3: Adım Adım Canlı Donanım Testleri

- [ ] **Simülatör Çakışma Koruması:** ESP32-S3 bağlandığında açık olan Node.js simülatörünün otomatik olarak `[ÇAKIŞMA ÖNLEME] ... pasif moda geçti` mesajı verdiğini veya simülatörü kapattığınızı doğrulayın.
- [ ] **Dashboard Bağlantısı:** Web panelinde `ESP32-S3 Çevrimiçi`, gerçek IP adresi ve Wi-Fi RSSI değerinin göründüğünü kontrol edin.
- [ ] **Kamera Akışı:** Dashboard kamera kartına `http://<ESP32_IP>:81/stream` yazıp **Bağlan**'a tıklayın ve canlı görüntüyü doğrulayın.
- [ ] **Termal Histerezis ve Güvenlik Testi:**
  - Oda sıcaklığında (<36.8°C) MOSFET ısıtıcının açıldığını ve 37.2°C civarında kapandığını izleyin.
  - DS18B20 data kablosunu geçici olarak çıkarıp ısıtıcının **1 saniye içinde kapandığını** ve Dashboard'da `Sensör Hatası` uyarısı çıktığını doğrulayın.
- [ ] **Servo Açı Kalibrasyonu:**
  - Dashboard üzerinden **1. Kapı Manuel Test** butonuna basın (`90° -> 0° -> 90°`).
  - **2. Kapı Manuel Test** butonuna basın (`90° -> 180° -> 90°`).
  - Mekanik kapı açıları farklıysa `config.h` içindeki `SERVO_ANGLE_*` değerlerini güncelleyin.
- [ ] **Edge Impulse Model Entegrasyonu:**
  - `docs/dataset-guide.md` rehberine göre eğittiğiniz Arduino `.zip` kütüphanesini ekleyin, `USE_EDGE_IMPULSE 1` yapın ve gerçek kene / kene değil nesneleriyle son kabul testini tamamlayın.
