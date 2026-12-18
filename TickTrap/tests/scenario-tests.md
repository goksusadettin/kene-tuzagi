# TickTrap – Senaryo ve Sistem Güvenliği Doğrulama Matrisi

## 1. Senaryo Test Tablosu (Bölüm 9 Karşılığı)

| # | Test Senaryosu | Tetikleme Yöntemi | Beklenen Sonuç | Otomatik Test Karşılığı |
|---|---|---|---|---|
| 1 | MQTT bağlantısı | Broker + Dashboard başlatılır | Dashboard `MQTT Bağlı` rozetini gösterir | `mqtt.integration.test.js` |
| 2 | Sıcaklık yayını | Simülatör çalışır (3 sn periyot) | 36.5°C–37.8°C arası sıcaklık ve ısıtıcı güncellenir | `simulator.test.js #3` |
| 3 | Kene senaryosu | Simülatörde `t` tuşu | `tick` rozeti görünür; **yalnızca 1. Kapı** açılır/kapanır | `simulator.test.js #4` |
| 4 | Kene değil senaryosu | Simülatörde `n` tuşu | `not_tick` rozeti görünür; **1. Kapı kapandıktan sonra 2. Kapı** açılır/kapanır | `simulator.test.js #5` |
| 5 | Aynı anda iki senaryo | `t` çalışırken hemen `n` tuşu | İkinci senaryo reddedilir, sıra bozulmaz | `simulator.test.js #6` |
| 6 | Kapı hareket ederken komut | Kapı açık/açılıyorken manuel buton | Dashboard butonu kilitler; MQTT'den gelse bile `command_rejected` döner | `simulator.test.js #6` & `dashboard.test.jsx` |
| 7 | 45°C üzeri sıcaklık | Simülatörde `h` tuşu | `heater_on: false`, `safety_cutoff: true`, Dashboard kırmızı alarm gösterir | `simulator.test.js #3` & `dashboard.test.jsx` |
| 8 | Sensör hatası | Simülatörde `e` tuşu | `temp_c: null`, ısıtıcı kapatılır, sensör hatası uyarısı gösterilir | `simulator.test.js #3` |
| 9 | MQTT bağlantı kaybı | Simülatörde `q` veya broker durdurma | Bağlantı kesildi uyarısı çıkar; eski veriler güncelmiş gibi gösterilmez | `mqtt.integration.test.js` & `dashboard.test.jsx` |
| 10 | Kamera bağlantı hatası | Geçersiz stream URL ile `Bağlan` | Hata mesajı ve profesyonel kamera placeholder gösterilir | `dashboard.test.jsx` |
| 11 | Geçersiz JSON | Bozuk payload yayını | Simülatör ve Dashboard çökmez, hata loglanır | `simulator.test.js #2` & `dashboard.test.jsx` |

---

## 2. Sistem Güvenliği ve 10 Hata Senaryosu Tepki Özeti (Bölüm 8)

| Hata Durumu | 1. Tespit Yöntemi | 2. Sistem Tepkisi | 3. Güvenli Varsayılan | 4. MQTT Bildirimi | 5. Dashboard Gösterimi |
|---|---|---|---|---|---|
| **MQTT kesilmesi** | `offline`/`close` olayı ve `gMqtt.connected()` | Bloklamayan periyodik yeniden bağlanma | Firmware'de termal görev bağımsız çalışmaya devam eder | Yeniden bağlanınca güncel `system/status` | Kırmızı `MQTT Bağlantısı Kesik` rozeti, eski veriler gizlenir |
| **Wi-Fi kaybı** | `WiFi.status() != WL_CONNECTED` | 5 sn aralıklarla bloklamayan `WiFi.begin` | MOSFET güvenliği yerel FreeRTOS görevinde sürer | Broker LWT ile `online: false` yayınlar | `ESP32-S3 Çevrimdışı` durumu |
| **DS18B20 okunamaması** | `<= -127°C` (`DEVICE_DISCONNECTED_C`) veya NaN | Anında MOSFET `LOW` yapılır | Isıtıcı **KAPALI** | `temp_c: null, heater_on: false, safety_cutoff: true, sensor_error: true` | `SENSÖR HATASI` uyarısı + Live Log hata kaydı |
| **Geçersiz sıcaklık verisi** | `85.0°C` reset değeri veya `[-10, 80]` dışı | Okuma reddedilir, ısıtıcı kapatılır | Isıtıcı **KAPALI** | `sensor_error: true, heater_on: false` | Sarı/kırmızı sensör uyarı şeridi |
| **45°C sınırının aşılması** | `tempC >= 45.0°C` (1 sn'lik yüksek öncelikli görev) | Anında `digitalWrite(PIN_HEATER_MOSFET, LOW)` | Isıtıcı **KAPALI** ve kesme aktif | Anında `safety_cutoff: true, heater_on: false` | Tam genişlikte kırmızı kritik alarm kutusu |
| **Servo hareketinin tamamlanamaması** | `GATE_STATE_WATCHDOG_MS` (6 sn) zaman aşımı | Servo 90° nötr açıya çekilir, kilit sıfırlanır | Nötr kapalı konum (`90°`) | İlgili kapı topic'inde `state: "closed", event: "timeout"` | Live Log'da zaman aşımı uyarısı |
| **Geçersiz MQTT komutu** | `deserializeJson` / `validateGateCommand` | Komut işlenmeden atılır, hareket중인 komutta reddedilir | Mevcut kapı durumu korunur | Hareket halindeyse `event: "command_rejected"` | Komut altında kırmızı ret mesajı |
| **Kamera bağlantı hatası** | `esp_camera_init != ESP_OK` veya `<img onError>` | HTTP sunucu 500 döner, UI akışı sıfırlar | MQTT karar/sıcaklık sistemi çalışmaya devam eder | `system/status` içinde `camera_ok: false` | Hata kutusu ve `Kamera Görüntüsü Aktif Değil` placeholder |
| **Model sonuç üretememesi** | `runTickInference() == false` veya düşük güven | Kapılar tetiklenmez | Kapılar **KAPALI** kalır | Yanlış/sahte karar yayınlanmaz | Son geçerli karar korunur veya beklemede kalır |
| **Simülatörün beklenmedik kapanması** | SIGINT yakalayıcı + MQTT Broker LWT | Zamanlayıcılar temizlenir, broker LWT tetikler | Cihaz çevrimdışı işaretlenir | `ticktrap/system/status` → `{"online": false, ...}` | `ESP32-S3 Çevrimdışı` ve `Bağlantı Kesildi` durumu |
