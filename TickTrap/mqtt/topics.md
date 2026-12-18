# TickTrap – Sabit MQTT Topic Sözleşmesi

Bu belge **ESP32-S3 Firmware**, **Node.js Simülatörü** ve **React Dashboard** modüllerinin tamamında birebir uygulanan merkezi MQTT protokol sözleşmesidir.

> **Kural:** Aşağıdaki 6 topic adı ve zorunlu JSON alanları sabittir ve değiştirilemez. Hata yönetimi ve kaynak çakışmasını önlemek amacıyla mesajlara geriye dönük uyumlu isteğe bağlı (opsiyonel) metadata alanları eklenmiştir.

---

## 1. Topic Özet Tablosu

| # | Topic | Yön (Yayın → Abone) | Retain | QoS | Açıklama |
|---|---|---|---|---|---|
| 1 | `ticktrap/system/status` | Cihaz / Simülatör → Dashboard | `true` | 1 | Cihaz çevrimiçi/çevrimdışı durumu, IP ve Wi-Fi RSSI (LWT destekli) |
| 2 | `ticktrap/telemetry/temp` | Cihaz / Simülatör → Dashboard | `false` | 0 | DS18B20 sıcaklık verisi, MOSFET ısıtıcı ve güvenlik kesmesi durumu |
| 3 | `ticktrap/vision/decision` | Cihaz / Simülatör → Dashboard | `false` | 1 | Kamera sınıflandırma sonucu (`tick` / `not_tick`) ve güven skoru |
| 4 | `ticktrap/gate/1/state` | Cihaz / Simülatör → Dashboard | `true` | 1 | 1. Kapı (Tuzak / Yönlendirme) anlık durum makinesi bildirimi |
| 5 | `ticktrap/gate/2/state` | Cihaz / Simülatör → Dashboard | `true` | 1 | 2. Kapı (Çıkış / Bypass) anlık durum makinesi bildirimi |
| 6 | `ticktrap/gate/command` | Dashboard → Cihaz / Simülatör | `false` | 1 | Web panelinden gönderilen manuel kapı tetikleme komutu |

---

## 2. Mesaj Şemaları

### 2.1 Cihaz Durumu – `ticktrap/system/status`

Cihaz veya simülatör bağlandığında `retained: true` olarak yayınlanır. Ayrıca MQTT **Last Will and Testament (LWT)** mesajı olarak da yapılandırılır; bağlantı beklenmedik biçimde koptuğunda broker otomatik olarak `"online": false` yayınlar.

```json
{
  "online": true,
  "ip": "192.168.1.50",
  "rssi": -62
}
```

**Zorunlu Alanlar:**
- `online` (`boolean`): Cihazın aktif bağlantı durumu.
- `ip` (`string`): Cihazın yerel IP adresi (simülatörde `"127.0.0.1"`).
- `rssi` (`number`): Wi-Fi sinyal gücü dBm cinsinden.

**Opsiyonel Ek Alanlar (Geriye Dönük Uyumlu):**
- `source` (`"device" | "simulator"`): Yayın kaynağını ayırt etmek ve simülatör/cihaz çakışmasını engellemek için kullanılır.
- `camera_ok` (`boolean`): OV2640 kamera başlatma durumu.
- `ts` (`number`): Unix timestamp (saniye).

---

### 2.2 Sıcaklık Telemetrisi – `ticktrap/telemetry/temp`

Her 3 saniyede bir yayınlanır.

```json
{
  "temp_c": 37.1,
  "heater_on": true,
  "safety_cutoff": false,
  "ts": 1700000000
}
```

**Zorunlu Alanlar:**
- `temp_c` (`number | null`): Santigrat cinsinden sıcaklık. Sensör okunamadığında `null` gönderilir.
- `heater_on` (`boolean`): AOD4184 MOSFET ısıtıcı çıkışı durumu (`true` = açık, `false` = kapalı).
- `safety_cutoff` (`boolean`): 45.0°C güvenlik üst sınırı aşıldığında veya sensör hatasında `true` olur ve ısıtıcı kesin olarak kapatılır.
- `ts` (`number`): Unix timestamp (saniye).

**Opsiyonel Ek Alanlar:**
- `sensor_error` (`boolean`): DS18B20 okuma hatası veya geçersiz veri (`-127°C`, `85°C` reset değeri vb.) tespit edildiğinde `true`.
- `source` (`"device" | "simulator"`): Yayın kaynağı.

---

### 2.3 Görüntü İşleme Kararı – `ticktrap/vision/decision`

Yeni bir görüntü sınıflandırması tamamlandığında yayınlanır.

```json
{
  "label": "tick",
  "confidence": 0.94,
  "ts": 1700000000
}
```

**Zorunlu Alanlar:**
- `label` (`"tick" | "not_tick"`): Yalnızca bu iki değerden biri olabilir.
- `confidence` (`number`): `0.0` ile `1.0` aralığında güven skoru. Dashboard üzerinde doğrulanır ve `%0`–`%100` formatına dönüştürülür.
- `ts` (`number`): Unix timestamp (saniye).

**Opsiyonel Ek Alanlar:**
- `simulated` (`boolean`): Gerçek Edge Impulse modeli yerine simülasyon/iskelet kararı üretildiğinde `true`.
- `error` (`string`): Model çıkarım hatası oluştuğunda açıklama metni.
- `source` (`"device" | "simulator"`): Yayın kaynağı.

---

### 2.4 Birinci Kapı Durumu – `ticktrap/gate/1/state`

1. Kapı (Tuzak / Yönlendirme) her durum değiştirdiğinde veya bir komut reddedildiğinde yayınlanır.

```json
{
  "state": "opening",
  "message": "1. Kapı açılıyor",
  "ts": 1700000000
}
```

### 2.5 İkinci Kapı Durumu – `ticktrap/gate/2/state`

2. Kapı (Çıkış / Bypass) her durum değiştirdiğinde veya bir komut reddedildiğinde yayınlanır.

```json
{
  "state": "closed",
  "message": "2. Kapı kapalı",
  "ts": 1700000000
}
```

**Geçerli `state` Değerleri:**
- `"opening"` – Kapı açılıyor (servo hedef açıya ilerliyor)
- `"open"` – Kapı tamamen açık (bekleme süresinde)
- `"closing"` – Kapı kapanıyor (servo nötr/kapalı açıya dönüyor)
- `"closed"` – Kapı kapalı ve hazır

**Opsiyonel Ek Alanlar:**
- `event` (`"state_change" | "command_rejected" | "timeout"`): Hareket sırasında gelen yeni komut reddedildiğinde mevcut `state` korunarak `event: "command_rejected"` ve açıklayıcı `message` yayınlanır.
- `source` (`"device" | "simulator"`): Yayın kaynağı.

---

### 2.6 Manuel Kapı Komutu – `ticktrap/gate/command`

Dashboard üzerindeki manuel test butonlarından gönderilir.

```json
{
  "gate": 1,
  "action": "trigger"
}
```

**Zorunlu Alanlar:**
- `gate` (`1 | 2`): Tetiklenecek kapı numarası (tam sayı `1` veya `2`).
- `action` (`"trigger"`): Kapı aç-bekle-kapat döngüsünü başlatır.

**Opsiyonel Ek Alanlar:**
- `ts` (`number`): Komut gönderim zamanı (Unix timestamp).
- `requestId` (`string`): Komut takibi için benzersiz kimlik.

---

## 3. Çakışma Önleme Kuralları (Simülatör vs. Gerçek Cihaz)

1. Hem ESP32-S3 hem de Node.js simülatörü durum mesajlarına `"source": "device"` veya `"source": "simulator"` ekler.
2. Simülatör ilk bağlandığında `ticktrap/system/status` üzerindeki retained mesajı kontrol eder. Eğer `"online": true` ve `"source": "device"` görürse **pasif gözlemci moduna** geçer; telemetri ve kapı kontrolü yayınlamaz.
3. Simülatör çalışırken gerçek ESP32-S3 çevrimiçi olursa simülatör otomatik olarak yayınlarını durdurur ve kullanıcıyı terminalde uyarır.
4. Dashboard aynı anda iki farklı kaynaktan (`device` ve `simulator`) mesaj geldiğini algılarsa üst panelde çakışma uyarısı gösterir.
