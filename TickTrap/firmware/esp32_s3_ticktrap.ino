/**
 * @file esp32_s3_ticktrap.ino
 * @brief TickTrap – Otomatik IoT Kene Tespit ve Yakalama Sistemi Ana Firmware Dosyası
 *
 * Donanım (SABİT):
 *   - Mikrodenetleyici : ESP32-S3 N16R8 (16MB Flash, 8MB OPI PSRAM)
 *   - Kamera           : OV2640 (camera_pins.h)
 *   - Sıcaklık Sensörü : DS18B20 (GPIO 1)
 *   - Isıtıcı Sürücü   : AOD4184 MOSFET (GPIO 2)
 *   - Kapı Servosu     : SG90 (GPIO 21 - Seçenek A açı bölgeleriyle 2 kapı yönetimi)
 *
 * Mimari Özellikler:
 *   1. Bloklamayan (millis() tabanlı) Wi-Fi ve MQTT bağlantı yönetimi + Last Will (LWT).
 *   2. Yüksek öncelikli, ağ/kamera işlemlerinden bağımsız FreeRTOS termal güvenlik görevi
 *      (45°C güvenlik kesmesi ve sensör hatasında anında MOSFET kapatma).
 *   3. delay() kullanmayan, isMoving korumalı çift mantıksal kapı durum makinesi
 *      (CLOSED -> OPENING -> OPEN -> CLOSING -> CLOSED).
 *   4. Görüntü alma (captureFrame) ve sınıflandırmayı (runTickInference) birbirinden ayıran
 *      OV2640 + Edge Impulse entegrasyon iskeleti ve MJPEG HTTP sunucusu (:81/stream).
 */

#include <Arduino.h>
#include <WiFi.h>
#include <time.h>
#include <PubSubClient.h>
#include <ArduinoJson.h>
#include <OneWire.h>
#include <DallasTemperature.h>
#include <ESP32Servo.h>
#include "esp_camera.h"
#include "img_converters.h"

#include "config.h"
#include "camera_pins.h"
#include "camera_server.h"

#if USE_EDGE_IMPULSE
  #include EDGE_IMPULSE_HEADER
#endif

// =============================================================================
// GLOBAL NESNELER VE SENKRONİZASYON
// =============================================================================
WiFiClient gWifiClient;
PubSubClient gMqtt(gWifiClient);

OneWire gOneWire(PIN_DS18B20);
DallasTemperature gTempSensor(&gOneWire);
Servo gGateServo;

SemaphoreHandle_t gCameraMutex = NULL;
SemaphoreHandle_t gThermalMutex = NULL;
bool gCameraInitialized = false;
bool gCameraServerStarted = false;

// =============================================================================
// TERMAL DURUM YAPISI (FreeRTOS güvenlik görevi tarafından güncellenir)
// =============================================================================
struct ThermalState {
  float tempC;
  bool validReading;
  bool heaterOn;
  bool safetyCutoff;
  bool cutoffAlertPending;
};

volatile ThermalState gThermal = {
  .tempC = 0.0f,
  .validReading = false,
  .heaterOn = false,
  .safetyCutoff = false,
  .cutoffAlertPending = false
};

// =============================================================================
// KAPI DURUM MAKİNESİ YAPILARI (delay() KULLANILMAZ)
// =============================================================================
enum GateStateEnum {
  GATE_CLOSED = 0,
  GATE_OPENING,
  GATE_OPEN,
  GATE_CLOSING
};

struct LogicalGate {
  uint8_t id;               // 1 veya 2
  GateStateEnum state;
  bool isMoving;
  uint8_t openAngle;        // Kapı 1 -> 0°, Kapı 2 -> 180°
  unsigned long stateEnteredMs;
  const char* stateTopic;
};

LogicalGate gGates[2] = {
  { 1, GATE_CLOSED, false, SERVO_ANGLE_GATE_1_OPEN, 0, TOPIC_GATE_1_STATE },
  { 2, GATE_CLOSED, false, SERVO_ANGLE_GATE_2_OPEN, 0, TOPIC_GATE_2_STATE }
};

// "Kene Değil" senaryosunda 1. kapı bittikten sonra 2. kapıyı tetikleyen sıra durumu
enum SequencePhase {
  SEQ_IDLE = 0,
  SEQ_WAIT_GATE1_FINISH_FOR_GATE2,
  SEQ_INTER_GATE_PAUSE
};

SequencePhase gSequencePhase = SEQ_IDLE;
unsigned long gSequenceTimerMs = 0;

// Görüntü işleme karar yapısı
struct InferenceResult {
  const char* label;   // "tick" veya "not_tick"
  float confidence;    // 0.0 - 1.0
  bool simulated;      // Gerçek model yoksa true
};

// Zamanlayıcı sayaçları
unsigned long gLastWifiAttemptMs = 0;
unsigned long gLastMqttAttemptMs = 0;
unsigned long gLastTempPublishMs = 0;
unsigned long gLastStatusPublishMs = 0;
unsigned long gLastInferenceMs = 0;

// =============================================================================
// YARDIMCI FONKSİYONLAR
// =============================================================================
unsigned long getUnixTimestamp() {
  time_t now;
  time(&now);
  if (now > 1700000000) {
    return (unsigned long)now;
  }
  // NTP henüz eşitlenmediyse yedek zaman damgası (0'dan büyük geçerli tamsayı)
  return 1700000000UL + (millis() / 1000UL);
}

const char* gateStateToString(GateStateEnum s) {
  switch (s) {
    case GATE_OPENING: return "opening";
    case GATE_OPEN:    return "open";
    case GATE_CLOSING: return "closing";
    case GATE_CLOSED:
    default:           return "closed";
  }
}

bool isAnyGateMoving() {
  return gGates[0].isMoving || gGates[1].isMoving || (gSequencePhase != SEQ_IDLE);
}

// MOSFET donanım çıkışını güvenli şekilde sürer
void setHeaterHardware(bool enable) {
  digitalWrite(PIN_HEATER_MOSFET, enable ? HIGH : LOW);
}

// =============================================================================
// MQTT YAYIN FONKSİYONLARI (Sabit Sözleşme)
// =============================================================================
void publishSystemStatus(bool online) {
  if (!gMqtt.connected()) return;

  JsonDocument doc;
  doc["online"] = online;
  doc["ip"] = WiFi.isConnected() ? WiFi.localIP().toString() : "0.0.0.0";
  doc["rssi"] = WiFi.isConnected() ? WiFi.RSSI() : -100;
  doc["source"] = "device";
  doc["camera_ok"] = gCameraInitialized;
  doc["ts"] = getUnixTimestamp();

  char buffer[256];
  serializeJson(doc, buffer, sizeof(buffer));
  gMqtt.publish(TOPIC_SYSTEM_STATUS, buffer, true); // retained
}

void publishTemperatureTelemetry() {
  if (!gMqtt.connected()) return;

  float tempC;
  bool validReading;
  bool heaterOn;
  bool safetyCutoff;

  if (xSemaphoreTake(gThermalMutex, pdMS_TO_TICKS(50)) == pdTRUE) {
    tempC = gThermal.tempC;
    validReading = gThermal.validReading;
    heaterOn = gThermal.heaterOn;
    safetyCutoff = gThermal.safetyCutoff;
    gThermal.cutoffAlertPending = false;
    xSemaphoreGive(gThermalMutex);
  } else {
    return;
  }

  JsonDocument doc;
  if (validReading) {
    doc["temp_c"] = serialized(String(tempC, 1));
    doc["sensor_error"] = false;
  } else {
    doc["temp_c"] = nullptr;
    doc["sensor_error"] = true;
  }
  doc["heater_on"] = heaterOn;
  doc["safety_cutoff"] = safetyCutoff;
  doc["source"] = "device";
  doc["ts"] = getUnixTimestamp();

  char buffer[256];
  serializeJson(doc, buffer, sizeof(buffer));
  gMqtt.publish(TOPIC_TELEMETRY_TEMP, buffer, false);
}

void publishGateEvent(uint8_t gateIndex, const char* message, const char* eventType, bool retainMsg) {
  if (!gMqtt.connected()) return;

  LogicalGate& g = gGates[gateIndex];
  JsonDocument doc;
  doc["state"] = gateStateToString(g.state);
  doc["message"] = message;
  doc["event"] = eventType;
  doc["source"] = "device";
  doc["ts"] = getUnixTimestamp();

  char buffer[256];
  serializeJson(doc, buffer, sizeof(buffer));
  gMqtt.publish(g.stateTopic, buffer, retainMsg);
}

void publishVisionDecision(const InferenceResult& res) {
  if (!gMqtt.connected()) return;

  float clampedConf = constrain(res.confidence, 0.0f, 1.0f);
  JsonDocument doc;
  doc["label"] = res.label;
  doc["confidence"] = serialized(String(clampedConf, 2));
  doc["simulated"] = res.simulated;
  doc["source"] = "device";
  doc["ts"] = getUnixTimestamp();

  char buffer[256];
  serializeJson(doc, buffer, sizeof(buffer));
  gMqtt.publish(TOPIC_VISION_DECISION, buffer, false);
}

// =============================================================================
// BÖLÜM 7.2: BAĞIMSIZ YÜKSEK ÖNCELİKLİ TERMAL GÜVENLİK GÖREVİ (FreeRTOS)
// =============================================================================
// Ağ veya kamera işlemleri gecikse bile bu görev her saniye DS18B20'yi okur ve
// 45°C aşımı ya da sensör kopukluğunda MOSFET'i anında kapatır.
void thermalSafetyTask(void* parameter) {
  gTempSensor.begin();
  gTempSensor.setResolution(12);
  gTempSensor.setWaitForConversion(false); // Bloklamayan asenkron dönüşüm
  gTempSensor.requestTemperatures();

  const TickType_t conversionWait = pdMS_TO_TICKS(TEMP_READ_INTERVAL_MS);

  for (;;) {
    vTaskDelay(conversionWait);

    float rawTemp = gTempSensor.getTempCByIndex(0);
    // Bir sonraki çevrim için yeni dönüşüm başlat
    gTempSensor.requestTemperatures();

    // DS18B20 hata kontrolü: DEVICE_DISCONNECTED_C (-127°C), 85.0°C ilk açılış reset değeri veya NaN
    bool isDisconnected = (rawTemp <= DEVICE_DISCONNECTED_C + 1.0f) || isnan(rawTemp);
    bool isPowerOnResetVal = (fabsf(rawTemp - 85.0f) < 0.05f);
    bool outOfPhysicalBounds = (rawTemp < TEMP_VALID_MIN_C || rawTemp > TEMP_VALID_MAX_C);

    bool valid = !isDisconnected && !isPowerOnResetVal && !outOfPhysicalBounds;
    bool nextHeater = false;
    bool nextCutoff = false;
    bool triggerImmediateAlert = false;

    if (!valid) {
      // KURAL: Sensör hatasında ısıtıcı kesinlikle kapalı tutulur!
      setHeaterHardware(false);
      nextHeater = false;
      nextCutoff = true;
      triggerImmediateAlert = true;
    } else if (rawTemp >= TEMP_SAFETY_MAX_C) {
      // KURAL: 45°C üzerinde MOSFET çıkışı kesinlikle kapatılır!
      setHeaterHardware(false);
      nextHeater = false;
      nextCutoff = true;
      triggerImmediateAlert = true;
    } else {
      // 37°C hedefi için histerezis kontrolü (36.8°C aç, 37.2°C kapat)
      bool prevHeater = gThermal.heaterOn;
      if (rawTemp <= TEMP_HYSTERESIS_LOW_C) {
        nextHeater = true;
      } else if (rawTemp >= TEMP_HYSTERESIS_HIGH_C) {
        nextHeater = false;
      } else {
        nextHeater = prevHeater;
      }
      nextCutoff = false;
      setHeaterHardware(nextHeater);
    }

    if (xSemaphoreTake(gThermalMutex, pdMS_TO_TICKS(50)) == pdTRUE) {
      bool prevCutoff = gThermal.safetyCutoff;
      gThermal.tempC = valid ? rawTemp : 0.0f;
      gThermal.validReading = valid;
      gThermal.heaterOn = nextHeater;
      gThermal.safetyCutoff = nextCutoff;
      if (triggerImmediateAlert && !prevCutoff) {
        gThermal.cutoffAlertPending = true;
      }
      xSemaphoreGive(gThermalMutex);
    }
  }
}

// =============================================================================
// BÖLÜM 7.3: SERVO MOTOR VE DURUM MAKİNESİ (millis() tabanlı, delay() YOK)
// =============================================================================
void initServoSafeStartup() {
  ESP32PWM::allocateTimer(2); // Kamera LEDC zamanlayıcılarıyla çakışmamak için Timer 2
  gGateServo.setPeriodHertz(50);
  gGateServo.attach(PIN_SERVO_SG90, 500, 2400);

  // Güvenli başlangıç: Nötr kapalı açıya sür ve tüm durumları sıfırla
  gGateServo.write(SERVO_ANGLE_NEUTRAL_CLOSED);
  for (int i = 0; i < 2; i++) {
    gGates[i].state = GATE_CLOSED;
    gGates[i].isMoving = false;
    gGates[i].stateEnteredMs = millis();
  }
  gSequencePhase = SEQ_IDLE;
}

bool startSingleGateCycle(uint8_t gateId) {
  if (gateId != 1 && gateId != 2) return false;
  uint8_t idx = gateId - 1;

  // isMoving kontrolü: Hareket sırasında yeni komut kabul edilmez
  if (gGates[0].isMoving || gGates[1].isMoving) {
    char rejectMsg[96];
    snprintf(rejectMsg, sizeof(rejectMsg),
             "%u. Kapı komutu reddedildi: Servo hareket halinde", gateId);
    publishGateEvent(idx, rejectMsg, "command_rejected", false);
    return false;
  }

  LogicalGate& g = gGates[idx];
  g.isMoving = true;
  g.state = GATE_OPENING;
  g.stateEnteredMs = millis();
  gGateServo.write(g.openAngle);

  char msg[64];
  snprintf(msg, sizeof(msg), "%u. Kapı açılıyor", g.id);
  publishGateEvent(idx, msg, "state_change", true);
  return true;
}

void startTickTrapSequence() {
  // Kene senaryosu: Servo Bypass (Farklı Canlı) yolunu kapatır, Tuzak (1. Kapı - 0°) yolunu açar
  if (isAnyGateMoving()) return;
  startSingleGateCycle(1);
}

void startNotTickBypassSequence() {
  // Farklı Canlı (Kene Değil) senaryosu: Servo Tuzak yolunu kapatır, doğrudan Bypass (2. Kapı - 180°) yolunu açar
  if (isAnyGateMoving()) return;
  startSingleGateCycle(2);
}

void updateGatesStateMachine() {
  unsigned long now = millis();

  for (uint8_t idx = 0; idx < 2; idx++) {
    LogicalGate& g = gGates[idx];
    if (!g.isMoving) continue;

    unsigned long elapsed = now - g.stateEnteredMs;

    // Güvenlik zaman aşımı (beklenmedik kilitlenmeye karşı)
    if (elapsed > GATE_STATE_WATCHDOG_MS) {
      gGateServo.write(SERVO_ANGLE_NEUTRAL_CLOSED);
      g.state = GATE_CLOSED;
      g.isMoving = false;
      g.stateEnteredMs = now;
      gSequencePhase = SEQ_IDLE;
      char errMsg[80];
      snprintf(errMsg, sizeof(errMsg), "%u. Kapı zaman aşımı: Güvenli kapalı konuma alındı", g.id);
      publishGateEvent(idx, errMsg, "timeout", true);
      continue;
    }

    if (g.state == GATE_OPENING && elapsed >= GATE_OPENING_DURATION_MS) {
      g.state = GATE_OPEN;
      g.stateEnteredMs = now;
      char msg[64];
      snprintf(msg, sizeof(msg), "%u. Kapı açıldı", g.id);
      publishGateEvent(idx, msg, "state_change", true);
    } else if (g.state == GATE_OPEN && elapsed >= GATE_HOLD_OPEN_DURATION_MS) {
      g.state = GATE_CLOSING;
      g.stateEnteredMs = now;
      gGateServo.write(SERVO_ANGLE_NEUTRAL_CLOSED);
      char msg[64];
      snprintf(msg, sizeof(msg), "%u. Kapı kapanıyor", g.id);
      publishGateEvent(idx, msg, "state_change", true);
    } else if (g.state == GATE_CLOSING && elapsed >= GATE_CLOSING_DURATION_MS) {
      g.state = GATE_CLOSED;
      g.isMoving = false;
      g.stateEnteredMs = now;
      char msg[64];
      snprintf(msg, sizeof(msg), "%u. Kapı kapalı", g.id);
      publishGateEvent(idx, msg, "state_change", true);
    }
  }

  // Çift kapılı "Kene Değil" sekans ilerletici
  if (gSequencePhase == SEQ_WAIT_GATE1_FINISH_FOR_GATE2 && !gGates[0].isMoving) {
    gSequencePhase = SEQ_INTER_GATE_PAUSE;
    gSequenceTimerMs = now;
  } else if (gSequencePhase == SEQ_INTER_GATE_PAUSE &&
             (now - gSequenceTimerMs >= GATE_INTER_SEQUENCE_MS)) {
    gSequencePhase = SEQ_IDLE;
    startSingleGateCycle(2);
  }
}

// =============================================================================
// BÖLÜM 7.4: OV2640 KAMERA VE EDGE IMPULSE SINIFLANDIRMA İSKELETİ
// =============================================================================
bool initCamera() {
  camera_config_t config;
  config.ledc_channel = LEDC_CHANNEL_0;
  config.ledc_timer = LEDC_TIMER_0;
  config.pin_d0 = Y2_GPIO_NUM;
  config.pin_d1 = Y3_GPIO_NUM;
  config.pin_d2 = Y4_GPIO_NUM;
  config.pin_d3 = Y5_GPIO_NUM;
  config.pin_d4 = Y6_GPIO_NUM;
  config.pin_d5 = Y7_GPIO_NUM;
  config.pin_d6 = Y8_GPIO_NUM;
  config.pin_d7 = Y9_GPIO_NUM;
  config.pin_xclk = XCLK_GPIO_NUM;
  config.pin_pclk = PCLK_GPIO_NUM;
  config.pin_vsync = VSYNC_GPIO_NUM;
  config.pin_href = HREF_GPIO_NUM;
  config.pin_sccb_sda = SIOD_GPIO_NUM;
  config.pin_sccb_scl = SIOC_GPIO_NUM;
  config.pin_pwdn = PWDN_GPIO_NUM;
  config.pin_reset = RESET_GPIO_NUM;
  config.xclk_freq_hz = 20000000;
  config.pixel_format = PIXFORMAT_JPEG;
  config.grab_mode = CAMERA_GRAB_LATEST;

  if (psramFound()) {
    // Sabit VGA (640x480) çift tampon: hem düşük bellek (~120 KB) hem 80x60 (1/8) bekçi taramasıyla tam uyumlu
    config.frame_size = FRAMESIZE_VGA;
    config.jpeg_quality = 10;
    config.fb_count = 2;
    config.fb_location = CAMERA_FB_IN_PSRAM;
  } else {
    config.frame_size = FRAMESIZE_QVGA;
    config.jpeg_quality = 14;
    config.fb_count = 1;
    config.fb_location = CAMERA_FB_IN_DRAM;
  }

  esp_err_t err = esp_camera_init(&config);
  if (err != ESP_OK) {
    Serial.printf("[KAMERA] Baslatma hatasi: 0x%x\n", err);
    return false;
  }

  // Donanımsal ISP Görüntü Kalitesi İyileştirmeleri (Sıfır CPU ve Sıfır Ek RAM Yükü)
  sensor_t* s = esp_camera_sensor_get();
  if (s) {
    s->set_lenc(s, 1);        // Köşe kararmalarını düzelt (köşelere sahte odaklanmayı önler)
    s->set_bpc(s, 1);         // Kötü piksel temizleme
    s->set_wpc(s, 1);         // Beyaz piksel parazit temizleme
    s->set_raw_gma(s, 1);     // Gama düzeltmesi
    s->set_aec2(s, 1);        // DSP destekli iç mekan otomatik pozlama
    s->set_awb_gain(s, 1);    // Otomatik beyaz dengesi kazancı
    s->set_sharpness(s, 2);   // İnce bacak detayları için kenar keskinliği
    s->set_denoise(s, 1);     // Sensör kumlanma azaltma
    s->set_gainceiling(s, GAINCEILING_8X);
    if (s->id.PID == OV5640_PID || s->id.PID == OV3660_PID) {
      s->set_vflip(s, 1);
    }
  }
  Serial.println("[KAMERA] Sensor + Donanimsal ISP basariyla baslatildi.");
  return true;
}

// =============================================================================
// SENSÖRSÜZ AKILLI BEKÇİ (4.8 KB 80x60 ARKA PLAN ÖZETİ İLE HAREKET UYANDIRMA)
// =============================================================================
#define SENTINEL_W 80
#define SENTINEL_H 60
static uint8_t  sBgLuma[SENTINEL_W * SENTINEL_H];     // Yalnızca 4.8 KB statik bellek!
static uint16_t sThumbRgb565[SENTINEL_W * SENTINEL_H]; // Geçici 1/8 ölçekli çözme tamponu (9.6 KB)
static bool     sBgInitialized = false;
static unsigned long gLastMotionCheckMs = 0;
static unsigned long gLastMotionTriggerMs = 0;

struct MotionFocusBox {
  bool detected;
  uint16_t activeCells;
  uint16_t x1, y1, x2, y2; // 640x480 koordinatlarında değişimin olduğu tam odak kutusu
};

bool checkSensorlessMotion(const camera_fb_t* fb, MotionFocusBox& outBox) {
  outBox = { false, 0, 0, 0, 0, 0 };
  if (!fb || fb->width != 640 || fb->height != 480) {
    // Beklenmedik çözünürlükte güvenlik için analiz izni ver
    outBox.detected = true;
    return true;
  }
  if (!jpg2rgb565(fb->buf, fb->len, (uint8_t*)sThumbRgb565, JPG_SCALE_8X)) {
    return false;
  }

  uint16_t minX = SENTINEL_W, minY = SENTINEL_H, maxX = 0, maxY = 0;
  uint16_t active = 0;

  // Kenar 4 hücrelik çerçeveyi dışarıda bırakarak (köşe gölgesi koruması) iç alanı tara
  for (uint16_t y = 4; y < SENTINEL_H - 4; y++) {
    for (uint16_t x = 4; x < SENTINEL_W - 4; x++) {
      uint32_t idx = y * SENTINEL_W + x;
      uint16_t px = sThumbRgb565[idx];
      uint8_t r = ((px >> 11) & 0x1F) << 3;
      uint8_t g = ((px >> 5) & 0x3F) << 2;
      uint8_t b = (px & 0x1F) << 3;
      uint8_t luma = (uint8_t)((r + (uint16_t)g * 2 + b) >> 2);

      if (!sBgInitialized) {
        sBgLuma[idx] = luma;
        continue;
      }

      int diff = abs((int)luma - (int)sBgLuma[idx]);
      if (diff >= MOTION_PIXEL_DIFF_THRESHOLD) {
        active++;
        if (x < minX) minX = x;
        if (x > maxX) maxX = x;
        if (y < minY) minY = y;
        if (y > maxY) maxY = y;
      } else {
        // Yavaş ışık değişimlerine karşı boş arka planı çok yumuşak güncelle (1/16 IIR)
        sBgLuma[idx] = (uint8_t)((15U * sBgLuma[idx] + luma) >> 4);
      }
    }
  }

  if (!sBgInitialized) {
    sBgInitialized = true;
    Serial.println("[BEKCI] Bos zemin referansi hafizaya alindi (4.8 KB). Uyku gozetimi aktif.");
    return false;
  }

  // Çok geniş ani ışık patlamasını (> %55 alan) sahne aydınlanma değişimi say ve referansı yenile
  if (active > (SENTINEL_W * SENTINEL_H * 55) / 100) {
    sBgInitialized = false;
    return false;
  }

  outBox.activeCells = active;
  if (active >= MOTION_MIN_ACTIVE_CELLS) {
    outBox.detected = true;
    outBox.x1 = minX * 8;
    outBox.y1 = minY * 8;
    outBox.x2 = (maxX + 1) * 8;
    outBox.y2 = (maxY + 1) * 8;
    return true;
  }
  return false;
}

/**
 * Kameradan tek kare alır (görüntü alma işlemi sınıflandırmadan ayrıdır).
 */
camera_fb_t* captureFrame() {
  if (!gCameraInitialized) return NULL;
  if (xSemaphoreTake(gCameraMutex, pdMS_TO_TICKS(200)) != pdTRUE) {
    return NULL;
  }
  camera_fb_t* fb = esp_camera_fb_get();
  if (!fb) {
    xSemaphoreGive(gCameraMutex);
    return NULL;
  }
  return fb;
}

void releaseFrame(camera_fb_t* fb) {
  if (fb) {
    esp_camera_fb_return(fb);
    xSemaphoreGive(gCameraMutex);
  }
}

/**
 * Görüntü sınıflandırma iskeleti (Edge Impulse run_classifier entegrasyon noktası).
 *
 * ÖNEMLİ UYARI: USE_EDGE_IMPULSE == 0 iken gerçek yapay zekâ modeli yüklü değildir!
 * Bu durumda fonksiyon gerçek kene tespiti YAPMAZ; yalnızca yazılım/kapı entegrasyonunu
 * doğrulamak için açıkça simulated=true olarak işaretlenmiş sahte (iskelet) sonuç döner.
 */
bool runTickInference(const camera_fb_t* fb, InferenceResult& outResult) {
  if (!fb || !fb->buf || fb->len == 0) {
    return false;
  }

#if USE_EDGE_IMPULSE
  // ---------------------------------------------------------------------------
  // GERÇEK EDGE IMPULSE ENTEGRASYON NOKTASI:
  // 1. fmt2rgb888(fb->buf, fb->len, PIXFORMAT_JPEG, snapshot_buf) ile RGB888'e çevirin.
  // 2. ei::signal_t signal oluşturup EI_CLASSIFIER_INPUT_WIDTH x HEIGHT boyutuna ölçekleyin.
  // 3. ei_impulse_result_t result = { 0 };
  //    EI_IMPULSE_ERROR err = run_classifier(&signal, &result, false);
  //    if (err != EI_IMPULSE_OK) return false;
  // 4. result.classification dizisinden en yüksek skoru outResult'a aktarın:
  //    outResult.simulated = false;
  // ---------------------------------------------------------------------------
  return false;
#else
  // SAHTE / İSKELET SINIFLANDIRMA (Gerçek model henüz eklenmedi):
  Serial.println("[UYARI] Edge Impulse modeli yuklu degil (USE_EDGE_IMPULSE=0). Sahte iskelet sonucu uretiliyor.");
  outResult.label = "not_tick";
  outResult.confidence = 0.0f;
  outResult.simulated = true;
  return false; // Gerçek model olmadan otomatik kapı tetiklenmesini engellemek için false döner
#endif
}

// =============================================================================
// BÖLÜM 7.1: MQTT MESAJ İŞLEME VE BLOKLAMAYAN BAĞLANTI YÖNETİMİ
// =============================================================================
void onMqttMessage(char* topic, byte* payload, unsigned int length) {
  if (strcmp(topic, TOPIC_GATE_COMMAND) != 0) {
    return;
  }

  JsonDocument doc;
  DeserializationError err = deserializeJson(doc, payload, length);
  if (err) {
    Serial.printf("[MQTT] Gecersiz JSON komutu reddedildi: %s\n", err.c_str());
    return;
  }

  if (!doc["gate"].is<int>() || !doc["action"].is<const char*>()) {
    Serial.println("[MQTT] Eksik alan iceren komut reddedildi.");
    return;
  }

  int gateId = doc["gate"].as<int>();
  const char* action = doc["action"].as<const char*>();

  if ((gateId != 1 && gateId != 2) || strcmp(action, "trigger") != 0) {
    Serial.println("[MQTT] Gecersiz gate veya action degeri reddedildi.");
    return;
  }

  if (gSequencePhase != SEQ_IDLE) {
    uint8_t idx = (uint8_t)(gateId - 1);
    publishGateEvent(idx, "Komut reddedildi: Aktif senaryo devam ediyor", "command_rejected", false);
    return;
  }

  startSingleGateCycle((uint8_t)gateId);
}

void maintainWifiNonBlocking() {
  if (WiFi.status() == WL_CONNECTED) {
    if (!gCameraServerStarted) {
      configTime(0, 0, NTP_SERVER_1, NTP_SERVER_2);
      startCameraWebServer();
      gCameraServerStarted = true;
      Serial.printf("[WEB] Kamera stream hazir: http://%s:%d/stream\n",
                    WiFi.localIP().toString().c_str(), CAMERA_HTTP_STREAM_PORT);
    }
    return;
  }

  unsigned long now = millis();
  if (now - gLastWifiAttemptMs >= WIFI_RECONNECT_INTERVAL_MS) {
    gLastWifiAttemptMs = now;
    Serial.println("[WIFI] Baglanti kontrol ediliyor / yeniden baslatiliyor...");
    WiFi.disconnect(false);
    WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  }
}

void maintainMqttNonBlocking() {
  if (WiFi.status() != WL_CONNECTED) return;

  if (gMqtt.connected()) {
    gMqtt.loop();
    return;
  }

  unsigned long now = millis();
  if (now - gLastMqttAttemptMs < MQTT_RECONNECT_INTERVAL_MS) {
    return;
  }
  gLastMqttAttemptMs = now;

  String clientId = String(MQTT_CLIENT_ID_PREFIX) + String((uint32_t)ESP.getEfuseMac(), HEX);

  // Last Will and Testament (LWT) mesajı
  JsonDocument willDoc;
  willDoc["online"] = false;
  willDoc["ip"] = WiFi.localIP().toString();
  willDoc["rssi"] = -100;
  willDoc["source"] = "device";
  char willBuf[192];
  serializeJson(willDoc, willBuf, sizeof(willBuf));

  Serial.print("[MQTT] Broker'a baglaniliyor... ");
  if (gMqtt.connect(clientId.c_str(), NULL, NULL, TOPIC_SYSTEM_STATUS, 1, true, willBuf)) {
    Serial.println("BAGLANDI");
    gMqtt.subscribe(TOPIC_GATE_COMMAND, 1);
    publishSystemStatus(true);
    publishGateEvent(0, "1. Kapı kapalı", "state_change", true);
    publishGateEvent(1, "2. Kapı kapalı", "state_change", true);
    publishTemperatureTelemetry();
  } else {
    Serial.printf("HATA (rc=%d), tekrar denenecek.\n", gMqtt.state());
  }
}

// =============================================================================
// ARDUINO SETUP & LOOP
// =============================================================================
void setup() {
  // 1. ÖNCE GÜVENLİK: MOSFET pini en başta kesinlikle LOW (kapalı) yapılır
  pinMode(PIN_HEATER_MOSFET, OUTPUT);
  setHeaterHardware(false);

  Serial.begin(115200);
  Serial.println("\n=== TickTrap ESP32-S3 N16R8 Baslatiliyor ===");

  gCameraMutex = xSemaphoreCreateMutex();
  gThermalMutex = xSemaphoreCreateMutex();

  // 2. Bağımsız yüksek öncelikli termal güvenlik görevini başlat (Core 1, Öncelik 5)
  xTaskCreatePinnedToCore(
    thermalSafetyTask,
    "ThermalSafety",
    4096,
    NULL,
    5,
    NULL,
    1
  );

  // 3. Servo güvenli başlangıç
  initServoSafeStartup();

  // 4. Kamera başlatma
  gCameraInitialized = initCamera();

  // 5. Wi-Fi & MQTT yapılandırması (bloklamayan başlangıç)
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  gLastWifiAttemptMs = millis();

  gMqtt.setServer(MQTT_BROKER_HOST, MQTT_BROKER_PORT);
  gMqtt.setBufferSize(512);
  gMqtt.setCallback(onMqttMessage);
}

void loop() {
  maintainWifiNonBlocking();
  maintainMqttNonBlocking();
  updateGatesStateMachine();

  unsigned long now = millis();

  // Acil güvenlik kesmesi oluştuysa 3 saniyeyi beklemeden anında MQTT bildirimi gönder
  if (gThermal.cutoffAlertPending && gMqtt.connected()) {
    publishTemperatureTelemetry();
    gLastTempPublishMs = now;
  }

  // Periyodik 3 saniyelik sıcaklık telemetrisi
  if (now - gLastTempPublishMs >= TEMP_PUBLISH_INTERVAL_MS) {
    gLastTempPublishMs = now;
    publishTemperatureTelemetry();
  }

  // Periyodik sistem durum kalp atışı (RSSI güncellemesi)
  if (now - gLastStatusPublishMs >= STATUS_PUBLISH_INTERVAL_MS) {
    gLastStatusPublishMs = now;
    publishSystemStatus(true);
  }

  // Sensörsüz Akıllı Bekçi + Olay Tetiklemeli Görüntü Sınıflandırma:
  // Kamera sürekli ağır çıkarım çalıştırmaz; yalnızca algılama alanında hareket/nesne gördüğünde uyanır.
  if (gCameraInitialized && !isAnyGateMoving()) {
#if MOTION_SENTINEL_ENABLED
    if ((now - gLastMotionCheckMs >= MOTION_CHECK_INTERVAL_MS) &&
        (now - gLastMotionTriggerMs >= MOTION_COOLDOWN_MS)) {
      gLastMotionCheckMs = now;
      camera_fb_t* fb = captureFrame();
      if (fb) {
        MotionFocusBox mbox;
        bool hasTarget = checkSensorlessMotion(fb, mbox);
        if (hasTarget) {
          gLastMotionTriggerMs = now;
          Serial.printf("[BEKCI] Hedef algilandi! Kutu:[%u,%u - %u,%u] (%u hucre) -> AI uyanıyor...\n",
                        mbox.x1, mbox.y1, mbox.x2, mbox.y2, mbox.activeCells);
          InferenceResult inf;
          bool validModelDecision = runTickInference(fb, inf);
          releaseFrame(fb);

          if (validModelDecision && inf.confidence >= VISION_CONFIDENCE_THRESHOLD) {
            publishVisionDecision(inf);
            if (strcmp(inf.label, "tick") == 0) {
              startTickTrapSequence();
            } else if (strcmp(inf.label, "not_tick") == 0) {
              startNotTickBypassSequence();
            }
          }
        } else {
          releaseFrame(fb); // Boş zemin: kareyi anında serbest bırak, AI çalıştırma!
        }
      }
    }
#else
    if (VISION_INFERENCE_INTERVAL_MS > 0 && (now - gLastInferenceMs >= VISION_INFERENCE_INTERVAL_MS)) {
      gLastInferenceMs = now;
      camera_fb_t* fb = captureFrame();
      if (fb) {
        InferenceResult inf;
        bool validModelDecision = runTickInference(fb, inf);
        releaseFrame(fb);
        if (validModelDecision && inf.confidence >= VISION_CONFIDENCE_THRESHOLD) {
          publishVisionDecision(inf);
          if (strcmp(inf.label, "tick") == 0) startTickTrapSequence();
          else if (strcmp(inf.label, "not_tick") == 0) startNotTickBypassSequence();
        }
      }
    }
#endif
  }
}
