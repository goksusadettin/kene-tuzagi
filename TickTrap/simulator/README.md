# TickTrap – Node.js MQTT Donanım Simülatörü

Fiziksel ESP32-S3 N16R8 donanımı gelmeden tüm TickTrap senaryolarını (DS18B20 sıcaklık telemetrisi, MOSFET ısıtıcı histerezisi, 45°C güvenlik kesmesi, kene/kene değil sınıflandırma kararları ve çift kapı durum makinesi) gerçek MQTT sözleşmesi üzerinden simüle eder.

---

## Kurulum ve Çalıştırma

Önce Mosquitto broker'ın çalıştığından emin olun (`mqtt/README.md`). Ardından:

```bash
cd simulator
npm install
npm start
```

Varsayılan olarak `mqtt://localhost:1883` adresine bağlanır. Farklı bir broker adresi için:

```bash
# Linux / macOS
MQTT_URL=mqtt://192.168.1.10:1883 npm start

# Windows PowerShell
$env:MQTT_URL="mqtt://192.168.1.10:1883"; npm start
```

---

## Klavye Kısayolları

| Tuş | İşlev | Beklenen Davranış |
|---|---|---|
| `t` | **Kene Senaryosu** | `label: "tick"` yayınlar, **yalnızca 1. Kapı** açılır → bekler → kapanır. |
| `n` | **Kene Değil Senaryosu** | `label: "not_tick"` yayınlar, önce **1. Kapı** açılıp kapanır, ardından **2. Kapı** açılıp kapanır. |
| `r` | **Rastgele Senaryo** | %50 olasılıkla `t` veya `n` çalıştırır. |
| `h` | **45°C Güvenlik Kesmesi** | Sıcaklığı >45°C seviyesine çıkarır, `safety_cutoff: true` ve `heater_on: false` yayınlar (tekrar basınca normale döner). |
| `e` | **Sensör Hatası** | DS18B20 okuma hatasını taklit eder (`temp_c: null`, `heater_on: false`). |
| `s` | **Durum Özeti** | Anlık bağlantı, senaryo, kapı ve sıcaklık durumunu terminale yazar. |
| `q` | **Güvenli Çıkış** | Aktif zamanlayıcıları temizler, `online: false` yayınlar ve çıkar. |

---

## Dosya Görevleri

- `src/topics.js` – Merkezi MQTT topic isimleri ve durum sabitleri.
- `src/validators.js` – Gelen/giden tüm JSON mesajları için şema doğrulayıcılar.
- `src/mqttClient.js` – Otomatik yeniden bağlanan MQTT istemcisi, LWT ve gerçek cihazla çakışma önleme sistemi.
- `src/sensorSimulator.js` – 3 saniyede bir 36.5°C–37.8°C aralığında gerçekçi sıcaklık ve 37°C histerezisli ısıtıcı simülasyonu.
- `src/visionSimulator.js` – Simüle `tick` / `not_tick` karar üreticisi (`simulated: true` işaretli).
- `src/gateController.js` – `opening -> open -> closing -> closed` durum makinesi ve `isMoving` kilidi.
- `src/scenarioManager.js` – Eşzamanlı senaryo çakışmalarını engelleyen asenkron senaryo yöneticisi.
- `src/index.js` – Ana uygulama ve klavye kontrol arayüzü.

---

## Otomatik Birim Testleri

```bash
cd simulator
npm test
```
