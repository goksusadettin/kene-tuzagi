# TickTrap – MQTT Haberleşme ve Hata Dayanıklılığı Testleri

## 1. Otomatik MQTT Entegrasyon Testini Çalıştırma

`simulator/test/mqtt.integration.test.js` dosyası gerçek bir Mosquitto sürecini ayağa kaldırır, WebSocket (`ws://`) ve TCP (`mqtt://`) dinleyicilerini uçtan uca doğrular:

```bash
cd simulator
npm test
```

Doğrulanan maddeler:
1. Merkezi 6 MQTT topic adının `simulator`, `dashboard` ve `firmware` arasında birebir tutarlılığı.
2. `ticktrap/system/status` retained ve çevrimdışı durum bildirimleri.
3. `ticktrap/telemetry/temp` periyodik sıcaklık yayını ve şema kontrolü.
4. Bozuk JSON (`{bozuk_json`) gönderildiğinde simülatör ve dashboard'un çökmemesi.
5. `tick` ve `not_tick` kararlarında kapı durum dizilerinin eksiksiz yayınlanması.

---

## 2. Manuel CLI ile MQTT Test Komutları

Broker ve Dashboard açıkken Mosquitto istemcileriyle tekil uç durumları test edebilirsiniz:

### 2.1 Geçersiz JSON Gönderimi (Sistem Çökmemeli)
```powershell
& "C:\Program Files\mosquitto\mosquitto_pub.exe" -h localhost -p 1883 -t "ticktrap/telemetry/temp" -m "{bozuk_veri"
```
**Beklenen Sonuç:** Dashboard çökmez; Live Log alanında *"Geçersiz JSON mesajı engellendi"* kaydı görünür.

### 2.2 45°C Üzeri Güvenlik Kesmesi Mesajı
```powershell
& "C:\Program Files\mosquitto\mosquitto_pub.exe" -h localhost -p 1883 -t "ticktrap/telemetry/temp" -m "{\"temp_c\":46.4,\"heater_on\":false,\"safety_cutoff\":true,\"ts\":1700000100}"
```
**Beklenen Sonuç:** Üst kontrol alanında kırmızı **KRİTİK GÜVENLİK UYARISI** görünür ve Live Log'a güvenlik kesmesi düşer.

### 2.3 Manuel Kapı Komutu
```powershell
& "C:\Program Files\mosquitto\mosquitto_pub.exe" -h localhost -p 1883 -t "ticktrap/gate/command" -m "{\"gate\":1,\"action\":\"trigger\"}"
```
**Beklenen Sonuç:** Simülatör 1. kapıyı `opening -> open -> closing -> closed` sırasıyla çalıştırır.
