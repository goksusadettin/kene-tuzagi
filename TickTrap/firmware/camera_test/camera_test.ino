/**
 * @file camera_test.ino
 * @brief TickTrap – Kamera Modülü Bağımsız Test Firmware'i (ESP32-S3 N16R8 + OV2640/OV5640)
 *
 * Amaç:
 *   Ana TickTrap firmware'ini (MQTT, DS18B20, MOSFET, servo) yüklemeden ÖNCE yalnızca kamera
 *   donanımını ve projenin kamera HTTP sözleşmesini doğrulamak.
 *
 * Projeyle birebir aynı olanlar:
 *   - Kamera pin düzeni      : ../camera_pins.h (CAMERA_MODEL_ESP32S3_EYE düzeni)
 *   - Kamera başlatma ayarı  : esp32_s3_ticktrap.ino -> initCamera() (JPEG, PSRAM, GRAB_LATEST)
 *   - HTTP uç noktaları      : :81/stream (MJPEG), :80/capture (JPEG), :80/health (JSON)
 *     -> Dashboard CameraCard bileşeni bu firmware'e de doğrudan bağlanır.
 *
 * Teste özel eklemeler:
 *   - Kart kendi Wi-Fi ağını açar (Access Point): SSID "ESP32-CAM-Test" (şifresiz)
 *   - http://192.168.4.1  adresinde dahili canlı izleme / kontrol sayfası
 *   - :80/control?var=...&val=... ile çözünürlük, kalite, ayna/çevirme ayarı
 *   - Seri port (115200) üzerinden kamera sensör kimliği ve durum raporu
 *
 * Arduino IDE ayarları (Araçlar menüsü):
 *   Board: ESP32S3 Dev Module | Flash Size: 16MB | PSRAM: OPI PSRAM
 *   Partition Scheme: Huge APP (3MB No OTA/1MB SPIFFS) | USB CDC On Boot: Disabled
 *   Kablo: Kart üzerindeki "USB-UART" yazan Type-C girişi
 */

#include <Arduino.h>
#include <WiFi.h>
#include "esp_camera.h"
#include "esp_http_server.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"

// =============================================================================
// 1. TEST AYARLARI
// =============================================================================
#define TEST_AP_SSID            "ESP32-CAM-Test"
#define TEST_AP_PASSWORD        ""          // Boş = şifresiz ağ (en az 8 karakter girerseniz şifreli olur)
#define TEST_AP_CHANNEL         6
#define CAMERA_HTTP_CONTROL_PORT 80         // config.h ile aynı
#define CAMERA_HTTP_STREAM_PORT  81         // config.h ile aynı
#define STATUS_REPORT_INTERVAL_MS 5000UL

// =============================================================================
// 2. KAMERA PİNLERİ (../camera_pins.h -> CAMERA_BOARD_ESP32S3_N16R8_CAM ile birebir aynı)
// =============================================================================
#define PWDN_GPIO_NUM     -1
#define RESET_GPIO_NUM    -1
#define XCLK_GPIO_NUM     15
#define SIOD_GPIO_NUM     4
#define SIOC_GPIO_NUM     5
#define Y9_GPIO_NUM       16
#define Y8_GPIO_NUM       17
#define Y7_GPIO_NUM       18
#define Y6_GPIO_NUM       12
#define Y5_GPIO_NUM       10
#define Y4_GPIO_NUM       8
#define Y3_GPIO_NUM       9
#define Y2_GPIO_NUM       11
#define VSYNC_GPIO_NUM    6
#define HREF_GPIO_NUM     7
#define PCLK_GPIO_NUM     13

// =============================================================================
// 3. GLOBAL DURUM
// =============================================================================
SemaphoreHandle_t gCameraMutex = NULL;
bool gCameraInitialized = false;
const char* gSensorName = "YOK";
uint16_t gSensorPid = 0;
volatile uint32_t gStreamClients = 0;
volatile uint32_t gFramesServed = 0;
unsigned long gLastStatusMs = 0;
unsigned long gLastUsbCmdMs = 0;

static httpd_handle_t sControlHttpd = NULL;
static httpd_handle_t sStreamHttpd = NULL;

#define PART_BOUNDARY "123456789000000000000987654321"
static const char* STREAM_CONTENT_TYPE = "multipart/x-mixed-replace;boundary=" PART_BOUNDARY;
static const char* STREAM_BOUNDARY = "\r\n--" PART_BOUNDARY "\r\n";
static const char* STREAM_PART = "Content-Type: image/jpeg\r\nContent-Length: %u\r\n\r\n";

// =============================================================================
// 4. DAHİLİ İZLEME SAYFASI (http://192.168.4.1)
// =============================================================================
static const char INDEX_HTML[] PROGMEM = R"HTML(<!doctype html>
<html lang="tr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>TickTrap Kamera Testi</title>
<style>
body{margin:0;font-family:system-ui,Segoe UI,Arial;background:#0f172a;color:#e2e8f0}
header{padding:14px 18px;background:#020617;border-bottom:1px solid #1e293b;display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px}
h1{font-size:17px;margin:0}.badge{font-size:12px;padding:4px 10px;border-radius:8px;border:1px solid #334155}
.ok{background:#064e3b;color:#6ee7b7;border-color:#047857}.err{background:#4c0519;color:#fda4af;border-color:#be123c}
main{max-width:900px;margin:0 auto;padding:16px}
.view{background:#020617;border:1px solid #1e293b;border-radius:14px;overflow:hidden;aspect-ratio:4/3;display:flex;align-items:center;justify-content:center}
.view img{width:100%;height:100%;object-fit:contain}
.panel{margin-top:14px;display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:10px}
.card{background:#111827;border:1px solid #1e293b;border-radius:12px;padding:12px}
label{font-size:12px;color:#94a3b8;display:block;margin-bottom:6px}
select,button,input[type=range]{width:100%}
select,button{background:#1e293b;color:#e2e8f0;border:1px solid #334155;border-radius:8px;padding:8px;font-size:13px;cursor:pointer}
button:hover{background:#334155}.row{display:flex;gap:8px}
code{color:#7dd3fc}small{color:#64748b}
</style></head><body>
<header><h1>TickTrap &middot; Kamera Testi</h1><span id="st" class="badge">Kontrol ediliyor...</span></header>
<main>
<div class="view"><img id="cam" alt="Canli kamera"></div>
<div class="panel">
 <div class="card"><label>Cozunurluk</label>
  <select id="framesize">
   <option value="5">QVGA 320x240 (TickTrap varsayilani)</option>
   <option value="8" selected>VGA 640x480</option>
   <option value="9">SVGA 800x600</option>
   <option value="10">XGA 1024x768</option>
   <option value="11">HD 1280x720</option>
  </select></div>
 <div class="card"><label>JPEG Kalitesi (dusuk sayi = daha net) <b id="qv">12</b></label>
  <input type="range" id="quality" min="6" max="40" value="12"></div>
 <div class="card"><label>Goruntu Yonu</label>
  <div class="row"><button onclick="tog('vflip')">Dikey Cevir</button><button onclick="tog('hmirror')">Ayna</button></div></div>
 <div class="card"><label>Islemler</label>
  <div class="row"><button onclick="window.open('/capture?t='+Date.now())">Fotograf Cek</button><button onclick="startStream()">Yayini Yenile</button></div></div>
</div>
<div class="card" style="margin-top:10px"><small id="info">-</small><br>
<small>Uc noktalar: <code>:81/stream</code> &middot; <code>/capture</code> &middot; <code>/health</code></small></div>
</main>
<script>
const h=location.hostname;const s={vflip:0,hmirror:0};
function startStream(){document.getElementById('cam').src='http://'+h+':81/stream?t='+Date.now();}
function ctl(v,val){return fetch('/control?var='+v+'&val='+val);}
function tog(v){s[v]=s[v]?0:1;ctl(v,s[v]);}
document.getElementById('framesize').onchange=e=>ctl('framesize',e.target.value).then(()=>setTimeout(startStream,300));
const q=document.getElementById('quality');q.oninput=()=>document.getElementById('qv').textContent=q.value;q.onchange=()=>ctl('quality',q.value);
async function health(){try{const r=await fetch('/health');const j=await r.json();const st=document.getElementById('st');
st.textContent=j.camera_ok?('Kamera OK: '+j.sensor):'Kamera HATASI';st.className='badge '+(j.camera_ok?'ok':'err');
s.vflip=j.vflip;s.hmirror=j.hmirror;
document.getElementById('info').textContent='Sensor: '+j.sensor+' | PSRAM: '+(j.psram?'var':'YOK')+' | Bos RAM: '+j.free_heap+' B | Yayin izleyici: '+j.stream_clients+' | Gonderilen kare: '+j.frames+' | Calisma: '+j.uptime_s+' sn';
}catch(e){const st=document.getElementById('st');st.textContent='Karta ulasilamiyor';st.className='badge err';}}
startStream();health();setInterval(health,3000);
</script></body></html>)HTML";

// =============================================================================
// 5. KAMERA BAŞLATMA (esp32_s3_ticktrap.ino -> initCamera() ile aynı temel ayarlar)
// =============================================================================
bool initCamera() {
  camera_config_t config = {};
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
    // Düşük bellek ve sıfır duraksama için sabit SVGA (800x600) çift tampon (~160 KB PSRAM).
    // Gereksiz UXGA tamponu ayrılmaz ve her karede çözünürlük değiştirme gecikmesi yaşanmaz.
    config.frame_size = FRAMESIZE_SVGA;
    config.jpeg_quality = 10;
    config.fb_count = 2;
    config.fb_location = CAMERA_FB_IN_PSRAM;
  } else {
    config.frame_size = FRAMESIZE_QVGA;
    config.jpeg_quality = 15;
    config.fb_count = 1;
    config.fb_location = CAMERA_FB_IN_DRAM;
  }

  esp_err_t err = esp_camera_init(&config);
  if (err != ESP_OK) {
    Serial.printf("[KAMERA] Baslatma HATASI: 0x%x\n", err);
    Serial.println("[KAMERA] Kontrol: Serit kablo yuvaya tam oturdu mu, siyah mandal kapali mi?");
    return false;
  }

  sensor_t* s = esp_camera_sensor_get();
  if (s) {
    gSensorPid = s->id.PID;
    switch (gSensorPid) {
      case OV2640_PID: gSensorName = "OV2640"; break;
      case OV3660_PID: gSensorName = "OV3660"; break;
      case OV5640_PID: gSensorName = "OV5640"; break;
      default:         gSensorName = "BILINMEYEN"; break;
    }
    s->set_framesize(s, psramFound() ? FRAMESIZE_SVGA : FRAMESIZE_QVGA);
    s->set_quality(s, 10);
    s->set_lenc(s, 1);          // Köşe kararması düzeltme (yanlış odaklanmayı engeller)
    s->set_bpc(s, 1);           // Bozuk siyah piksel temizleme
    s->set_wpc(s, 1);           // Beyaz parazit piksel temizleme
    s->set_raw_gma(s, 1);       // Sensör içi gama eğrisi
    s->set_aec2(s, 1);          // DSP iç mekan pozlama dengesi
    s->set_sharpness(s, 2);     // Kenar keskinliği artırma
    s->set_contrast(s, 1);      // Küçük eklembacaklı bacak detayları için kontrast
    s->set_denoise(s, 1);       // Sensör kumlanma azaltma
    s->set_awb_gain(s, 1);      // Otomatik beyaz dengesi kazancı aktif
    s->set_gainceiling(s, GAINCEILING_8X);
    if (gSensorPid == OV5640_PID || gSensorPid == OV3660_PID) {
      s->set_vflip(s, 1);
    }
  }
  Serial.printf("[KAMERA] %s (PID 0x%04X) basariyla baslatildi.\n", gSensorName, gSensorPid);
  return true;
}

// =============================================================================
// 6. HTTP İŞLEYİCİLERİ (camera_server.h ile aynı sözleşme + test sayfası)
// =============================================================================
static void addCorsHeaders(httpd_req_t* req) {
  httpd_resp_set_hdr(req, "Access-Control-Allow-Origin", "*");
}

static esp_err_t indexHandler(httpd_req_t* req) {
  httpd_resp_set_type(req, "text/html; charset=utf-8");
  return httpd_resp_send(req, INDEX_HTML, HTTPD_RESP_USE_STRLEN);
}

static esp_err_t healthHandler(httpd_req_t* req) {
  addCorsHeaders(req);
  httpd_resp_set_type(req, "application/json");
  int vflip = 0, hmirror = 0;
  sensor_t* s = gCameraInitialized ? esp_camera_sensor_get() : NULL;
  if (s) { vflip = s->status.vflip; hmirror = s->status.hmirror; }
  char buf[320];
  snprintf(buf, sizeof(buf),
           "{\"camera_ok\":%s,\"stream_port\":%d,\"sensor\":\"%s\",\"psram\":%s,"
           "\"free_heap\":%u,\"stream_clients\":%u,\"frames\":%u,\"uptime_s\":%lu,"
           "\"vflip\":%d,\"hmirror\":%d}",
           gCameraInitialized ? "true" : "false", CAMERA_HTTP_STREAM_PORT, gSensorName,
           psramFound() ? "true" : "false", (unsigned)ESP.getFreeHeap(),
           (unsigned)gStreamClients, (unsigned)gFramesServed, millis() / 1000UL, vflip, hmirror);
  return httpd_resp_send(req, buf, HTTPD_RESP_USE_STRLEN);
}

static esp_err_t captureHandler(httpd_req_t* req) {
  addCorsHeaders(req);
  if (!gCameraInitialized) {
    httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, "Kamera hazir degil");
    return ESP_FAIL;
  }
  if (xSemaphoreTake(gCameraMutex, pdMS_TO_TICKS(1000)) != pdTRUE) {
    httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, "Kamera mesgul");
    return ESP_FAIL;
  }
  camera_fb_t* fb = esp_camera_fb_get();
  if (!fb) {
    xSemaphoreGive(gCameraMutex);
    httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, "Kare alinamadi");
    return ESP_FAIL;
  }
  httpd_resp_set_type(req, "image/jpeg");
  httpd_resp_set_hdr(req, "Content-Disposition", "inline; filename=ticktrap.jpg");
  esp_err_t res = httpd_resp_send(req, (const char*)fb->buf, fb->len);
  esp_camera_fb_return(fb);
  xSemaphoreGive(gCameraMutex);
  return res;
}

static esp_err_t controlHandler(httpd_req_t* req) {
  addCorsHeaders(req);
  char query[64] = {0}, var[24] = {0}, val[12] = {0};
  if (httpd_req_get_url_query_str(req, query, sizeof(query)) != ESP_OK ||
      httpd_query_key_value(query, "var", var, sizeof(var)) != ESP_OK ||
      httpd_query_key_value(query, "val", val, sizeof(val)) != ESP_OK) {
    httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "var ve val gerekli");
    return ESP_FAIL;
  }
  sensor_t* s = gCameraInitialized ? esp_camera_sensor_get() : NULL;
  if (!s) {
    httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, "Kamera hazir degil");
    return ESP_FAIL;
  }
  int v = atoi(val);
  int res = -1;
  xSemaphoreTake(gCameraMutex, pdMS_TO_TICKS(1000));
  if (!strcmp(var, "framesize") && v >= 0 && v <= FRAMESIZE_HD) res = s->set_framesize(s, (framesize_t)v);
  else if (!strcmp(var, "quality")) res = s->set_quality(s, v);
  else if (!strcmp(var, "vflip"))   res = s->set_vflip(s, v);
  else if (!strcmp(var, "hmirror")) res = s->set_hmirror(s, v);
  xSemaphoreGive(gCameraMutex);
  if (res != 0) {
    httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Ayar uygulanamadi");
    return ESP_FAIL;
  }
  Serial.printf("[KONTROL] %s = %d\n", var, v);
  return httpd_resp_send(req, "OK", 2);
}

static esp_err_t streamHandler(httpd_req_t* req) {
  addCorsHeaders(req);
  if (!gCameraInitialized) {
    httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, "Kamera baslatilamadi");
    return ESP_FAIL;
  }
  esp_err_t res = httpd_resp_set_type(req, STREAM_CONTENT_TYPE);
  if (res != ESP_OK) return res;

  gStreamClients++;
  Serial.println("[YAYIN] Yeni izleyici baglandi.");
  char partBuf[64];
  while (true) {
    if (xSemaphoreTake(gCameraMutex, pdMS_TO_TICKS(300)) != pdTRUE) {
      vTaskDelay(pdMS_TO_TICKS(30));
      continue;
    }
    camera_fb_t* fb = esp_camera_fb_get();
    if (!fb) {
      xSemaphoreGive(gCameraMutex);
      res = ESP_FAIL;
      break;
    }
    size_t hlen = snprintf(partBuf, sizeof(partBuf), STREAM_PART, fb->len);
    res = httpd_resp_send_chunk(req, STREAM_BOUNDARY, strlen(STREAM_BOUNDARY));
    if (res == ESP_OK) res = httpd_resp_send_chunk(req, partBuf, hlen);
    if (res == ESP_OK) res = httpd_resp_send_chunk(req, (const char*)fb->buf, fb->len);
    esp_camera_fb_return(fb);
    xSemaphoreGive(gCameraMutex);
    if (res != ESP_OK) break;
    gFramesServed++;
    vTaskDelay(pdMS_TO_TICKS(20));
  }
  gStreamClients--;
  Serial.println("[YAYIN] Izleyici ayrildi.");
  return res;
}

void startCameraWebServer() {
  httpd_config_t config = HTTPD_DEFAULT_CONFIG();
  config.server_port = CAMERA_HTTP_CONTROL_PORT;
  config.ctrl_port = 32768;

  httpd_uri_t indexUri   = { .uri = "/",        .method = HTTP_GET, .handler = indexHandler,   .user_ctx = NULL };
  httpd_uri_t captureUri = { .uri = "/capture", .method = HTTP_GET, .handler = captureHandler, .user_ctx = NULL };
  httpd_uri_t healthUri  = { .uri = "/health",  .method = HTTP_GET, .handler = healthHandler,  .user_ctx = NULL };
  httpd_uri_t controlUri = { .uri = "/control", .method = HTTP_GET, .handler = controlHandler, .user_ctx = NULL };

  if (httpd_start(&sControlHttpd, &config) == ESP_OK) {
    httpd_register_uri_handler(sControlHttpd, &indexUri);
    httpd_register_uri_handler(sControlHttpd, &captureUri);
    httpd_register_uri_handler(sControlHttpd, &healthUri);
    httpd_register_uri_handler(sControlHttpd, &controlUri);
  } else {
    Serial.println("[HTTP] :80 sunucusu baslatilamadi!");
  }

  httpd_config_t streamConfig = HTTPD_DEFAULT_CONFIG();
  streamConfig.server_port = CAMERA_HTTP_STREAM_PORT;
  streamConfig.ctrl_port = 32769;
  httpd_uri_t streamUri = { .uri = "/stream", .method = HTTP_GET, .handler = streamHandler, .user_ctx = NULL };

  if (httpd_start(&sStreamHttpd, &streamConfig) == ESP_OK) {
    httpd_register_uri_handler(sStreamHttpd, &streamUri);
  } else {
    Serial.println("[HTTP] :81 yayin sunucusu baslatilamadi!");
  }
}

// =============================================================================
// 7. USB SERİ PORT ÜZERİNDEN DOĞRUDAN JPEG AKTARIMI (921600 BAUD, İNTERNET KOPMADAN)
// =============================================================================
void sendUsbJpegFrame(framesize_t targetSize) {
  if (!gCameraInitialized) {
    Serial.println("\n<<ERR:NO_CAM>>");
    return;
  }
  if (xSemaphoreTake(gCameraMutex, pdMS_TO_TICKS(1000)) != pdTRUE) {
    Serial.println("\n<<ERR:BUSY>>");
    return;
  }

  sensor_t* s = esp_camera_sensor_get();
  if (s && s->status.framesize != targetSize) {
    s->set_framesize(s, targetSize);
    // Çözünürlük değiştiğinde ilk kareyi boşaltıp taze kare al
    camera_fb_t* stale = esp_camera_fb_get();
    if (stale) esp_camera_fb_return(stale);
    delay(35);
  }

  // En güncel kareyi yakala
  camera_fb_t* fb = esp_camera_fb_get();
  if (!fb) {
    xSemaphoreGive(gCameraMutex);
    Serial.println("\n<<ERR:FB_NULL>>");
    return;
  }

  Serial.printf("\n<<JPG:%u>>\n", (unsigned)fb->len);
  Serial.write(fb->buf, fb->len);
  Serial.print("\n<<END>>\n");
  Serial.flush();

  esp_camera_fb_return(fb);
  xSemaphoreGive(gCameraMutex);
  gFramesServed++;
}

void pollUsbSerialCommands() {
  static char cmdBuf[32];
  static uint8_t cmdLen = 0;

  while (Serial.available() > 0) {
    char c = (char)Serial.read();
    if (c == '\n' || c == '\r') {
      if (cmdLen > 0) {
        cmdBuf[cmdLen] = '\0';
        cmdLen = 0;
        gLastUsbCmdMs = millis();
        if (strcmp(cmdBuf, "PREVIEW") == 0 || strcmp(cmdBuf, "CAPTURE") == 0 || strcmp(cmdBuf, "CAPTURE_HD") == 0) {
          // Çözünürlük değiştirmeden sabit SVGA (800x600) tamponu ile sıfır gecikmeli akıcı çekim
          sendUsbJpegFrame(FRAMESIZE_SVGA);
        } else if (strncmp(cmdBuf, "SET:", 4) == 0) {
          // Örn: SET:quality=8, SET:brightness=1, SET:contrast=2, SET:sharpness=2, SET:vflip=1, SET:hmirror=1
          char* eq = strchr(cmdBuf + 4, '=');
          sensor_t* s = gCameraInitialized ? esp_camera_sensor_get() : NULL;
          if (eq && s) {
            *eq = '\0';
            const char* k = cmdBuf + 4;
            int v = atoi(eq + 1);
            if (!strcmp(k, "quality")) s->set_quality(s, v);
            else if (!strcmp(k, "brightness")) s->set_brightness(s, v);
            else if (!strcmp(k, "contrast")) s->set_contrast(s, v);
            else if (!strcmp(k, "saturation")) s->set_saturation(s, v);
            else if (!strcmp(k, "sharpness")) s->set_sharpness(s, v);
            else if (!strcmp(k, "ae_level")) s->set_ae_level(s, v);
            else if (!strcmp(k, "vflip")) s->set_vflip(s, v);
            else if (!strcmp(k, "hmirror")) s->set_hmirror(s, v);
            Serial.printf("\n<<SET_OK:%s=%d>>\n", k, v);
          }
        } else if (strcmp(cmdBuf, "PING") == 0) {
          Serial.printf("\n<<PONG:%s:%d>>\n", gSensorName, gCameraInitialized ? 1 : 0);
        }
      }
    } else if (cmdLen < sizeof(cmdBuf) - 1) {
      cmdBuf[cmdLen++] = c;
    }
  }
}

// =============================================================================
// 8. SETUP / LOOP
// =============================================================================
void setup() {
  Serial.setRxBufferSize(256);
  Serial.begin(921600);
  delay(300);
  Serial.println();
  Serial.println("==============================================");
  Serial.println(" TickTrap Kamera Testi (ESP32-S3 N16R8)");
  Serial.println("==============================================");
  Serial.printf("[SISTEM] PSRAM: %s (%u KB), Flash: %u MB\n",
                psramFound() ? "VAR" : "YOK", (unsigned)(ESP.getPsramSize() / 1024),
                (unsigned)(ESP.getFlashChipSize() / (1024 * 1024)));

  gCameraMutex = xSemaphoreCreateMutex();
  gCameraInitialized = initCamera();

  WiFi.mode(WIFI_AP);
  bool apOk = strlen(TEST_AP_PASSWORD) >= 8
                ? WiFi.softAP(TEST_AP_SSID, TEST_AP_PASSWORD, TEST_AP_CHANNEL)
                : WiFi.softAP(TEST_AP_SSID, NULL, TEST_AP_CHANNEL);
  WiFi.setSleep(false);
  if (apOk) {
    Serial.printf("[WIFI] Ag acildi: \"%s\" (%s)\n", TEST_AP_SSID,
                  strlen(TEST_AP_PASSWORD) >= 8 ? "sifreli" : "sifresiz");
  } else {
    Serial.println("[WIFI] Erisim noktasi acilamadi!");
  }

  startCameraWebServer();
  String ip = WiFi.softAPIP().toString();
  Serial.printf("[HTTP] Izleme sayfasi : http://%s/\n", ip.c_str());
  Serial.printf("[HTTP] MJPEG yayini   : http://%s:%d/stream\n", ip.c_str(), CAMERA_HTTP_STREAM_PORT);
  Serial.printf("[HTTP] Tek kare       : http://%s/capture\n", ip.c_str());
  Serial.println("[HAZIR] Test basladi.");
}

void loop() {
  pollUsbSerialCommands();
  if ((millis() - gLastUsbCmdMs > 15000UL) && (millis() - gLastStatusMs >= STATUS_REPORT_INTERVAL_MS)) {
    gLastStatusMs = millis();
    Serial.printf("[DURUM] Kamera:%s Sensor:%s | Wi-Fi cihaz:%d | Izleyici:%u | Kare:%u | BosRAM:%u\n",
                  gCameraInitialized ? "OK" : "HATA", gSensorName, WiFi.softAPgetStationNum(),
                  (unsigned)gStreamClients, (unsigned)gFramesServed, (unsigned)ESP.getFreeHeap());
  }
  delay(5);
}
