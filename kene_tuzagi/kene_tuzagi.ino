#include <Kene_tuzagi_inferencing.h>
#include "edge-impulse-sdk/dsp/image/image.hpp"
#include "esp_camera.h"
#include "img_converters.h"
#include <OneWire.h>
#include <DallasTemperature.h>
#include <WiFi.h>
#include <WebServer.h>

// ---- BURAYI KENDI WI-FI BILGINLE DOLDUR (2.4 GHz) ----
const char *WIFI_ADI = "WIFI_ADI_BURAYA";
const char *WIFI_SIFRE = "WIFI_SIFRESI_BURAYA";

// Renk testi: model hep ayni sinifi seciyorsa 1 yap, yukle, tekrar dene
#define RENK_TERS 0

#define SERVO_PIN 14
#define SERVO_CH  4
#define ACI_X 45
#define ACI_Z 90
#define ACI_Y 135
#define ESIK  0.80f
#define ONAY  2
#define DS_PIN 21
#define LED_PIN 48

OneWire oneWire(DS_PIN);
DallasTemperature sensors(&oneWire);
WebServer server(80);

uint8_t *rgb = NULL;
uint8_t *sonJpg = NULL;
size_t sonJpgLen = 0;
const size_t JPG_MAX = 150000;

int keneSayisi = 0, bocekSayisi = 0;
bool bosaltiyor = false, isitici = false;
unsigned long bosaltZaman = 0, sogumaZaman = 0, isiZaman = 0, sonKararMs = 0;
float sicaklik = 0, pKene = 0, pBocek = 0, pBos = 0, sonGuven = 0;
String onceki = "", sonKarar = "-";
int ardisik = 0, servoNow = ACI_Z;

const char SAYFA[] PROGMEM = R"rawliteral(
<!DOCTYPE html><html lang="tr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Akıllı Kene Tuzağı</title>
<style>
body{font-family:system-ui,sans-serif;margin:0;background:#0f1b2d;color:#e8eef7}
.w{max-width:720px;margin:auto;padding:16px}
h1{font-size:20px;margin:0 0 12px}
.g{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.k{background:#1b2d4a;border-radius:12px;padding:12px}
.k small{display:block;color:#93a4bd;font-size:12px;margin-bottom:2px}
.k b{font-size:26px}
.kene{background:#4a1f26}.bocek{background:#1f3556}
.b{height:10px;background:#0f1b2d;border-radius:5px;overflow:hidden;margin:3px 0 10px}
.b i{display:block;height:100%;width:0;transition:width .4s}
img{width:100%;border-radius:12px;margin-top:10px;background:#000;min-height:120px}
.n{color:#93a4bd;font-size:12px;margin-top:10px}
</style></head><body><div class="w">
<h1>Akıllı Kene Tuzağı <span id="ol" style="font-size:12px;color:#7ad08a">&#9679;</span></h1>
<div class="g">
<div class="k"><small>Sıcaklık</small><b id="t">-</b></div>
<div class="k"><small>Isıtıcı (simüle)</small><b id="h">-</b></div>
<div class="k kene"><small>Kene</small><b id="ke">0</b></div>
<div class="k bocek"><small>Böcek</small><b id="bo">0</b></div>
</div>
<div class="k" style="margin-top:10px">
<small>Son karar</small><b id="kr" style="font-size:18px">-</b>
<small id="kz" style="margin-top:6px"></small>
<small style="margin-top:6px">Servo</small><b id="sv" style="font-size:18px">-</b>
</div>
<div class="k" style="margin-top:10px">
<small>Model olasılıkları (canlı)</small>
<div style="font-size:13px">kene <span id="pk"></span></div><div class="b"><i id="bk" style="background:#e63946"></i></div>
<div style="font-size:13px">böcek <span id="po"></span></div><div class="b"><i id="bb" style="background:#5b9bf0"></i></div>
<div style="font-size:13px">boş <span id="pb"></span></div><div class="b"><i id="bs" style="background:#8a97ab"></i></div>
</div>
<img id="f" alt="Son kamera görüntüsü">
<div class="n">Isıtıcı, gerçek sıcaklıkla sürülen LED ile simüle edilmiştir. Sayfa 2 sn'de bir yenilenir.</div>
</div>
<script>
const $=id=>document.getElementById(id);
async function g(){
 try{
  const d=await (await fetch('/durum')).json();
  $('t').textContent=d.t.toFixed(1)+' °C';
  $('h').textContent=d.isitici?'Açık':'Kapalı';
  $('ke').textContent=d.kene;$('bo').textContent=d.bocek;
  $('kr').textContent=d.karar==='-'?'henüz yok':(d.karar==='kene'?'Kene → X kapısı':'Böcek → Y kapısı');
  $('kz').textContent=d.sn<0?'':('Güven '+d.guven.toFixed(2)+' · '+d.sn+' sn önce');
  $('sv').textContent=d.servo+'° '+(d.servo==45?'(X)':d.servo==135?'(Y)':'(nötr)');
  $('pk').textContent=d.pk.toFixed(2);$('po').textContent=d.po.toFixed(2);$('pb').textContent=d.pb.toFixed(2);
  $('bk').style.width=(d.pk*100)+'%';$('bb').style.width=(d.po*100)+'%';$('bs').style.width=(d.pb*100)+'%';
  $('f').src='/foto?'+Date.now();
  $('ol').style.color='#7ad08a';
 }catch(e){$('ol').style.color='#e63946';}
}
g();setInterval(g,2000);
</script></body></html>
)rawliteral";

void servoAci(int aci) {
  servoNow = aci;
  int us = map(aci, 0, 180, 500, 2400);
  ledcWrite(SERVO_PIN, (uint32_t)(us / 20000.0 * 16383));
}

bool kameraBaslat() {
  camera_config_t c = {};
  c.ledc_channel = LEDC_CHANNEL_0;
  c.ledc_timer = LEDC_TIMER_0;
  c.pin_d0 = 11; c.pin_d1 = 9; c.pin_d2 = 8; c.pin_d3 = 10;
  c.pin_d4 = 12; c.pin_d5 = 18; c.pin_d6 = 17; c.pin_d7 = 16;
  c.pin_xclk = 15; c.pin_pclk = 13; c.pin_vsync = 6; c.pin_href = 7;
  c.pin_sccb_sda = 4; c.pin_sccb_scl = 5;
  c.pin_pwdn = -1; c.pin_reset = -1;
  c.xclk_freq_hz = 20000000;
  c.pixel_format = PIXFORMAT_JPEG;
  c.frame_size = FRAMESIZE_VGA;
  c.jpeg_quality = 12;
  c.fb_count = 1;
  c.fb_location = CAMERA_FB_IN_PSRAM;
  c.grab_mode = CAMERA_GRAB_LATEST;
  if (esp_camera_init(&c) != ESP_OK) return false;
  sensor_t *s = esp_camera_sensor_get();
  s->set_framesize(s, FRAMESIZE_VGA);
  s->set_quality(s, 12);
  s->set_brightness(s, 0);
  s->set_contrast(s, 0);
  s->set_saturation(s, 0);
  s->set_sharpness(s, 0);
  s->set_ae_level(s, -3);
  s->set_whitebal(s, 0);
  s->set_awb_gain(s, 1);
  s->set_wb_mode(s, 3);
  s->set_exposure_ctrl(s, 1);
  s->set_gain_ctrl(s, 1);
  s->set_raw_gma(s, 1);
  s->set_lenc(s, 1);
  return true;
}

static int ei_get_data(size_t offset, size_t length, float *out) {
  size_t px = offset * 3, o = 0;
  while (length--) {
#if RENK_TERS
    out[o++] = (rgb[px] << 16) | (rgb[px + 1] << 8) | rgb[px + 2];
#else
    out[o++] = (rgb[px + 2] << 16) | (rgb[px + 1] << 8) | rgb[px];
#endif
    px += 3;
  }
  return 0;
}

bool siniflandir(String &et, float &p) {
  camera_fb_t *fb = esp_camera_fb_get();
  if (!fb) return false;
  if (fb->len <= JPG_MAX) { memcpy(sonJpg, fb->buf, fb->len); sonJpgLen = fb->len; }
  bool ok = fmt2rgb888(fb->buf, fb->len, PIXFORMAT_JPEG, rgb);
  esp_camera_fb_return(fb);
  if (!ok) return false;
  ei::image::processing::crop_and_interpolate_rgb888(
    rgb, 640, 480, rgb, EI_CLASSIFIER_INPUT_WIDTH, EI_CLASSIFIER_INPUT_HEIGHT);
  signal_t signal;
  signal.total_length = EI_CLASSIFIER_INPUT_WIDTH * EI_CLASSIFIER_INPUT_HEIGHT;
  signal.get_data = &ei_get_data;
  ei_impulse_result_t r;
  if (run_classifier(&signal, &r, false) != EI_IMPULSE_OK) return false;
  p = 0; et = "";
  for (size_t i = 0; i < EI_CLASSIFIER_LABEL_COUNT; i++) {
    const char *lb = r.classification[i].label;
    float v = r.classification[i].value;
    if (strcmp(lb, "kene") == 0) pKene = v;
    else if (strcmp(lb, "bocek") == 0) pBocek = v;
    else if (strcmp(lb, "bos") == 0) pBos = v;
    Serial.printf("%s %.2f  ", lb, v);
    if (v > p) { p = v; et = lb; }
  }
  Serial.printf("| T=%.1f %s\n", sicaklik, isitici ? "ISITICI:ACIK" : "ISITICI:KAPALI");
  return true;
}

void isiKontrol() {
  if (millis() - isiZaman < 1000) return;
  isiZaman = millis();
  float t = sensors.getTempCByIndex(0);
  sensors.requestTemperatures();
  if (t < -100) return;
  sicaklik = t;
  if (t >= 42) isitici = false;
  else if (t < 28) isitici = true;
  else if (t > 31) isitici = false;
  if (isitici) neopixelWrite(LED_PIN, 40, 0, 0);
  else neopixelWrite(LED_PIN, 0, 0, 0);
}

void hAna() { server.send_P(200, "text/html; charset=utf-8", SAYFA); }

void hDurum() {
  char b[360];
  long sn = sonKararMs ? (long)((millis() - sonKararMs) / 1000) : -1;
  snprintf(b, sizeof(b),
    "{\"t\":%.1f,\"isitici\":%s,\"kene\":%d,\"bocek\":%d,\"karar\":\"%s\",\"guven\":%.2f,"
    "\"servo\":%d,\"sn\":%ld,\"pk\":%.2f,\"po\":%.2f,\"pb\":%.2f}",
    sicaklik, isitici ? "true" : "false", keneSayisi, bocekSayisi, sonKarar.c_str(),
    sonGuven, servoNow, sn, pKene, pBocek, pBos);
  server.sendHeader("Cache-Control", "no-store");
  server.send(200, "application/json", b);
}

void hFoto() {
  if (!sonJpgLen) { server.send(404, "text/plain", "yok"); return; }
  server.sendHeader("Cache-Control", "no-store");
  server.send_P(200, "image/jpeg", (const char *)sonJpg, sonJpgLen);
}

void setup() {
  Serial.begin(115200);
  delay(1000);
  rgb = (uint8_t *)ps_malloc(640 * 480 * 3);
  sonJpg = (uint8_t *)ps_malloc(JPG_MAX);
  if (!rgb || !sonJpg) { Serial.println("PSRAM HATA"); while (1) delay(1000); }
  if (!kameraBaslat()) { Serial.println("KAMERA HATA"); while (1) delay(1000); }
  ledcAttachChannel(SERVO_PIN, 50, 14, SERVO_CH);
  servoAci(ACI_Z);
  sensors.begin();
  sensors.setWaitForConversion(false);
  sensors.requestTemperatures();

  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_ADI, WIFI_SIFRE);
  WiFi.setSleep(false);
  unsigned long s0 = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - s0 < 15000) { delay(300); Serial.print("."); }
  if (WiFi.status() == WL_CONNECTED) {
    Serial.printf("\nSite adresi: http://%s\n", WiFi.localIP().toString().c_str());
    server.on("/", hAna);
    server.on("/durum", hDurum);
    server.on("/foto", hFoto);
    server.begin();
  } else {
    Serial.println("\nWi-Fi baglanamadi, site kapali (tuzak yine calisir)");
  }
  Serial.println("Hazir");
}

void loop() {
  if (WiFi.status() == WL_CONNECTED) server.handleClient();
  isiKontrol();
  unsigned long now = millis();
  if (bosaltiyor) {
    if (now - bosaltZaman > 2500) { servoAci(ACI_Z); bosaltiyor = false; sogumaZaman = now; }
    delay(10);
    return;
  }
  if (now - sogumaZaman < 3000) { delay(10); return; }
  String et; float p;
  if (!siniflandir(et, p)) return;
  bool hedef = (et == "kene" || et == "bocek") && p >= ESIK;
  if (hedef && et == onceki) ardisik++; else ardisik = hedef ? 1 : 0;
  onceki = hedef ? et : "";
  if (ardisik >= ONAY) {
    if (et == "kene") { keneSayisi++; Serial.println("KARAR: KENE -> X kapisi"); servoAci(ACI_X); }
    else { bocekSayisi++; Serial.println("KARAR: BOCEK -> Y kapisi"); servoAci(ACI_Y); }
    sonKarar = et; sonGuven = p; sonKararMs = now;
    Serial.printf("Sayac: kene=%d bocek=%d\n", keneSayisi, bocekSayisi);
    bosaltiyor = true; bosaltZaman = now; ardisik = 0; onceki = "";
  }
  delay(100);
}
