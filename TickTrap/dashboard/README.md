# TickTrap – Gerçek Zamanlı Web Kontrol Paneli (Dashboard)

React, Vite, Tailwind CSS, `mqtt.js` ve `lucide-react` ile geliştirilmiş koyu temalı, tek sayfalık IoT kontrol panelidir.

---

## Kurulum ve Çalıştırma

Mosquitto broker'ın `9001` WebSocket portu açık şekilde çalıştığından emin olun. Ardından:

```bash
cd dashboard
npm install
npm run dev
```

Tarayıcıdan `http://localhost:5173` adresini açın.

Varsayılan MQTT WebSocket adresi `ws://localhost:9001`'dir. Değiştirmek için `.env` dosyasında `VITE_MQTT_WS_URL=ws://192.168.1.10:9001` tanımlayabilirsiniz.

---

## Özellikler ve Bileşen Mimarisi

- `src/components/Header.jsx` & `ConnectionStatus.jsx` – Sistem adı/logosu, MQTT ve ESP32-S3 bağlantı durumu, IP, RSSI, anlık sıcaklık özeti ve **45°C üzeri kırmızı güvenlik alarmı**.
- `src/components/CameraCard.jsx` – MJPEG stream URL girişi (`http://<ESP32_IP>:81/stream`), Bağlan / Bağlantıyı Kes kontrolü, hata yakalama ve profesyonel placeholder.
- `src/components/DetectionCard.jsx` – `tick` (Kırmızı KENE rozeti) ve `not_tick` (Yeşil KENE DEĞİL rozeti), `0–1` doğrulamalı yüzde güven skoru ve zaman damgası.
- `src/components/TemperatureCard.jsx` – DS18B20 anlık sıcaklık, 37°C hedef göstergesi, MOSFET ısıtıcı durumu ve bağlantı kesildiğinde eski verileri gizleyen koruma.
- `src/components/GateCard.jsx` – **1. Kapı (Tuzak / Yönlendirme)** ve **2. Kapı (Çıkış / Bypass)** için durum adımları, son işlem ve hareket sırasında kilitlenen manuel test butonları.
- `src/components/LiveLog.jsx` – Son 200 olayı bellekte tutan, türe göre filtrelenebilir ve temizlenebilir gerçek zamanlı olay akışı.

---

## Derleme ve Test Komutları

```bash
cd dashboard
npm test        # Vitest otomatik birim ve bileşen testleri
npm run build   # Üretim (production) derlemesi doğrulaması
```
