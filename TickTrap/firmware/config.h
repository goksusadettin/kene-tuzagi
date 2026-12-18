#ifndef TICKTRAP_CONFIG_H
#define TICKTRAP_CONFIG_H

/**
 * @file config.h
 * @brief TickTrap ESP32-S3 N16R8 sabit donanım pinleri, çalışma parametreleri ve
 *        merkezi MQTT topic sözleşmesi.
 *
 * ÖNEMLİ: Donanım listesi, GPIO pin numaraları ve MQTT topic adları sabittir.
 *         Değiştirilmemelidir.
 */

// =============================================================================
// 1. AĞ VE MQTT BROKER YAPILANDIRMASI (Kurulum öncesi kendi ağ bilginizi girin)
// =============================================================================
#define WIFI_SSID             "YOUR_WIFI_SSID"
#define WIFI_PASSWORD         "YOUR_WIFI_PASSWORD"

#define MQTT_BROKER_HOST      "192.168.1.10"   // Mosquitto çalışan bilgisayarın yerel IP adresi
#define MQTT_BROKER_PORT      1883
#define MQTT_CLIENT_ID_PREFIX "ticktrap-esp32s3-"

// NTP Zaman Eşitleme (Unix timestamp üretimi için)
#define NTP_SERVER_1          "pool.ntp.org"
#define NTP_SERVER_2          "time.nist.gov"

// =============================================================================
// 2. SABİT DONANIM GPIO PİN ATAMALARI (DEĞİŞTİRMEYİN)
// =============================================================================
// Mikrodenetleyici : ESP32-S3 N16R8 (16 MB Flash, 8 MB OPI PSRAM)
// Kamera           : OV2640 (camera_pins.h içinde tanımlı)
#define PIN_DS18B20           1     // DS18B20 OneWire veri pini (4.7k pull-up direnci ile)
#define PIN_HEATER_MOSFET     2     // AOD4184 N-Kanal MOSFET Gate pini (LOW = Kapalı, HIGH = Açık)
#define PIN_SERVO_SG90        21    // SG90 PWM sinyal pini

// =============================================================================
// 3. SABİT MQTT TOPIC SÖZLEŞMESİ (mqtt/topics.md ile birebir aynı)
// =============================================================================
#define TOPIC_SYSTEM_STATUS   "ticktrap/system/status"
#define TOPIC_TELEMETRY_TEMP  "ticktrap/telemetry/temp"
#define TOPIC_VISION_DECISION "ticktrap/vision/decision"
#define TOPIC_GATE_1_STATE    "ticktrap/gate/1/state"
#define TOPIC_GATE_2_STATE    "ticktrap/gate/2/state"
#define TOPIC_GATE_COMMAND    "ticktrap/gate/command"

// =============================================================================
// 4. TERMAL KONTROL VE GÜVENLİK PARAMETRELERİ
// =============================================================================
#define TEMP_TARGET_C         37.0f
#define TEMP_HYSTERESIS_LOW_C 36.8f   // Bu değerin altında ısıtıcı AÇILIR
#define TEMP_HYSTERESIS_HIGH_C 37.2f  // Bu değerin üstünde ısıtıcı KAPANIR
#define TEMP_SAFETY_MAX_C     45.0f   // KRİTİK ÜST SINIR: Aşılırsa MOSFET kesin kapatılır!
#define TEMP_VALID_MIN_C      -10.0f  // Alt geçerlilik sınırı (-127°C kopukluk hatasını yakalar)
#define TEMP_VALID_MAX_C      80.0f   // Üst geçerlilik sınırı (85°C DS18B20 power-on reset değerini filtreler)

#define TEMP_READ_INTERVAL_MS     1000UL  // Güvenlik kontrolü için saniyede 1 okuma
#define TEMP_PUBLISH_INTERVAL_MS  3000UL  // Her 3 saniyede bir MQTT telemetri yayını
#define STATUS_PUBLISH_INTERVAL_MS 15000UL

// =============================================================================
// 5. TEK SERVO İLE ÇİFT MANTIKSAL KAPI AÇI BÖLGELERİ (SEÇENEK A)
// =============================================================================
// GPIO 21 üzerindeki tek SG90 servo motor, açı bölgeleriyle 2 kapıyı yönetir:
// - 90°  : Her iki kapı kapalı (Nötr güvenli konum)
// - 0°   : 1. Kapı (Tuzak / Yönlendirme) açık
// - 180° : 2. Kapı (Çıkış / Bypass) açık
#define SERVO_ANGLE_NEUTRAL_CLOSED  90
#define SERVO_ANGLE_GATE_1_OPEN     0
#define SERVO_ANGLE_GATE_2_OPEN     180

// millis() tabanlı durum makinesi geçiş süreleri (delay() KULLANILMAZ)
#define GATE_OPENING_DURATION_MS    750UL
#define GATE_HOLD_OPEN_DURATION_MS  1600UL
#define GATE_CLOSING_DURATION_MS    750UL
#define GATE_INTER_SEQUENCE_MS      350UL   // Kene değil senaryosunda 1. kapıdan 2. kapıya geçiş aralığı
#define GATE_STATE_WATCHDOG_MS      6000UL  // Takılı kalma güvenlik zaman aşımı

// =============================================================================
// 6. KAMERA VE EDGE IMPULSE SINIFLANDIRMA AYARLARI
// =============================================================================
// Edge Impulse model kütüphanenizi Arduino IDE'ye ekledikten sonra 1 yapın:
#define USE_EDGE_IMPULSE            0
// #define EDGE_IMPULSE_HEADER      <TickTrap_inferencing.h>

// Sensörsüz Akıllı Bekçi (Motion Sentinel) Ayarları (4.8 KB 80x60 Arka Plan Özeti)
// Kamera sürekli yapay zekâ çalıştırmaz; saniyede ~1 kez hafif kare farkı kontrolü yapar
// ve yalnızca sahneye bir canlı/nesne girdiğinde uyanıp sınıflandırmayı tetikler.
#define MOTION_SENTINEL_ENABLED      1
#define MOTION_CHECK_INTERVAL_MS     850UL   // Bekleme modunda göz kırpma aralığı (ms)
#define MOTION_PIXEL_DIFF_THRESHOLD  22      // 0-255 parlaklık fark eşiği (gölge/kumlanmayı yoksayar)
#define MOTION_MIN_ACTIVE_CELLS      6       // 80x60 ızgarada en az değişen hücre sayısı (~%0.12 alan = 2mm kene)
#define MOTION_COOLDOWN_MS           3500UL  // Karar sonrası yeniden tetikleme bekleme süresi

// Otomatik periyodik çıkarım (MOTION_SENTINEL_ENABLED == 0 ise kullanılır)
#define VISION_INFERENCE_INTERVAL_MS 10000UL
#define VISION_CONFIDENCE_THRESHOLD  0.70f

// Kamera HTTP MJPEG Sunucu Portları (Dashboard CameraCard bağlantısı için)
#define CAMERA_HTTP_CONTROL_PORT    80      // /capture ve /health uç noktaları
#define CAMERA_HTTP_STREAM_PORT     81      // :81/stream MJPEG canlı yayın uç noktası

// Yeniden bağlanma bekleme aralıkları (bloklamayan)
#define WIFI_RECONNECT_INTERVAL_MS  5000UL
#define MQTT_RECONNECT_INTERVAL_MS  3000UL

#endif // TICKTRAP_CONFIG_H
