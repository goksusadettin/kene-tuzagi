# TickTrap – Mosquitto MQTT Broker Kurulum ve Çalıştırma Rehberi

TickTrap sistemindeki tüm bileşenler (**ESP32-S3**, **Node.js Simülatörü** ve **React Dashboard**) yerel bir **Eclipse Mosquitto** broker üzerinden haberleşir.

- **TCP Portu (`1883`):** ESP32-S3 Firmware ve Node.js Simülatörü için.
- **WebSocket Portu (`9001`):** React Web Dashboard (`ws://localhost:9001`) için.

---

## 1. Windows 10 / 11 Kurulum ve Çalıştırma

### Kurulum
1. Resmi indirme sayfasından Windows yükleyicisini indirin: https://mosquitto.org/download/
2. Kurulumu varsayılan dizine (`C:\Program Files\mosquitto`) tamamlayın.

### Önemli Not: Windows Servis Çakışması
Mosquitto kurulduğunda Windows'ta varsayılan olarak arka planda yalnızca `1883` portunu dinleyen bir Windows Servisi (`mosquitto`) başlatabilir. Bizim `mqtt/mosquitto.conf` dosyamız hem `1883` hem `9001` (WebSocket) portunu açtığı için önce varsayılan servisi durdurmanız gerekebilir:

```powershell
# Yönetici PowerShell ile varsayılan servisi durdurma (port 1883 meşgulse):
Stop-Service mosquitto -ErrorAction SilentlyContinue
```

### TickTrap Yapılandırmasıyla Çalıştırma
Proje kök dizinindeyken (`TickTrap/`):

```powershell
# Doğrudan çalıştırma:
& "C:\Program Files\mosquitto\mosquitto.exe" -c .\mqtt\mosquitto.conf -v

# Veya hazır yardımcı betik ile:
powershell -ExecutionPolicy Bypass -File .\scripts\start-broker.ps1
```

---

## 2. Linux (Ubuntu / Debian) Kurulum ve Çalıştırma

### Kurulum
```bash
sudo apt update
sudo apt install -y mosquitto mosquitto-clients
```

### Varsayılan Servisi Durdurma ve Özel Yapılandırmayla Başlatma
```bash
# Arka plan servisi 1883 portunu tutuyorsa durdurun:
sudo systemctl stop mosquitto

# TickTrap yapılandırmasıyla çalıştırın:
mosquitto -c ./mqtt/mosquitto.conf -v

# Veya yardımcı betik ile:
chmod +x ./scripts/start-broker.sh
./scripts/start-broker.sh
```

---

## 3. MQTT Bağlantısını Doğrulama

Broker çalışırken ikinci bir terminal açarak mesaj alışverişini test edebilirsiniz:

### Abone Olma (Dinleme)
```powershell
# Windows:
& "C:\Program Files\mosquitto\mosquitto_sub.exe" -h localhost -p 1883 -t "ticktrap/#" -v

# Linux:
mosquitto_sub -h localhost -p 1883 -t "ticktrap/#" -v
```

### Test Mesajı Gönderme
```powershell
# Windows:
& "C:\Program Files\mosquitto\mosquitto_pub.exe" -h localhost -p 1883 -t "ticktrap/system/status" -m "{\"online\":true,\"ip\":\"127.0.0.1\",\"rssi\":-50}"

# Linux:
mosquitto_pub -h localhost -p 1883 -t "ticktrap/system/status" -m '{"online":true,"ip":"127.0.0.1","rssi":-50}'
```

Abone terminalinde mesajı görüyorsanız broker hazırdır.

---

## 4. ESP32-S3 Bağlantısı İçin Güvenlik Duvarı Notu

Gerçek ESP32-S3 kartı bilgisayarınızdaki Mosquitto broker'a Wi-Fi üzerinden bağlanırken Windows Güvenlik Duvarı `1883` portuna gelen bağlantıyı engelleyebilir. Donanım aşamasında yerel ağdan erişim için:

```powershell
# Yönetici PowerShell (yalnızca gerçek ESP32 bağlanacağında gerekir):
New-NetFirewallRule -DisplayName "TickTrap Mosquitto MQTT 1883" -Direction Inbound -Protocol TCP -LocalPort 1883 -Action Allow
```
