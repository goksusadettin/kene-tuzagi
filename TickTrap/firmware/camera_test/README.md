# TickTrap – Kamera Testi (`camera_test`)

Ana firmware'i yüklemeden önce **yalnızca kamerayı** doğrulamak için hazırlanmış bağımsız sketch.
Pin düzeni, kamera başlatma ayarları ve HTTP uç noktaları ana projeyle (`../camera_pins.h`,
`../camera_server.h`, `initCamera()`) birebir aynıdır; bu yüzden Dashboard'daki **CameraCard**
bileşeni bu firmware'e de doğrudan bağlanır.

## Nasıl Test Edilir?

1. Kartı **`USB-UART`** yazan Type-C girişinden bilgisayara bağlayın ve yazılımı yükleyin.
2. Telefon veya bilgisayardan **`ESP32-CAM-Test`** Wi-Fi ağına bağlanın (şifresiz).
   *(Bu ağın interneti yoktur; telefon "İnternet yok, bağlı kalınsın mı?" diye sorarsa **Evet** deyin.)*
3. Tarayıcıdan açın:

| Adres | Ne işe yarar? |
|---|---|
| `http://192.168.4.1` | Dahili test sayfası: canlı görüntü, çözünürlük/kalite, çevirme, fotoğraf çekme |
| `http://192.168.4.1:81/stream` | Ham MJPEG canlı yayın (Dashboard CameraCard bunu kullanır) |
| `http://192.168.4.1/capture` | Tek JPEG fotoğraf |
| `http://192.168.4.1/health` | JSON durum: `camera_ok`, sensör adı, PSRAM, boş RAM |

4. **Dashboard ile test:** `cd dashboard && npm run dev` → `http://localhost:5173` → Kamera kartında
   **"Kamera Testi (ESP32-CAM-Test) · 192.168.4.1"** hızlı seçim düğmesine basıp **Bağlan**.

## Arduino IDE Ayarları

| Ayar | Değer |
|---|---|
| Board | `ESP32S3 Dev Module` |
| Flash Size | `16MB (128Mb)` |
| PSRAM | `OPI PSRAM` |
| Partition Scheme | `Huge APP (3MB No OTA/1MB SPIFFS)` |
| USB CDC On Boot | `Disabled` (USB-UART girişi kullanıldığı için) |
| Port | `USB-UART` girişinin COM portu (bu bilgisayarda `COM7`) |

Komut satırından aynı ayarlarla:

```powershell
arduino-cli compile --upload -p COM7 `
  --fqbn "esp32:esp32:esp32s3:PSRAM=opi,FlashSize=16M,PartitionScheme=huge_app,CDCOnBoot=default" `
  firmware/camera_test
```

## Seri Port Mesajları (115200 baud)

```text
[SISTEM] PSRAM: VAR (8192 KB), Flash: 16 MB
[KAMERA] OV5640 (PID 0x5640) basariyla baslatildi.
[WIFI] Ag acildi: "ESP32-CAM-Test" (sifresiz)
[HTTP] Izleme sayfasi : http://192.168.4.1/
```

`[KAMERA] Baslatma HATASI` görürseniz: kartın USB'sini çıkarın, kamera şeridini yuvaya
tam oturtup siyah mandalı kapatın ve tekrar deneyin.
