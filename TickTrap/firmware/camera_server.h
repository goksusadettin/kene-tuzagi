#ifndef TICKTRAP_CAMERA_SERVER_H
#define TICKTRAP_CAMERA_SERVER_H

/**
 * @file camera_server.h
 * @brief ESP32-S3 üzerinde MJPEG canlı yayın (:81/stream), tek kare yakalama (/capture)
 *        ve durum kontrolü (/health) sunan hafif HTTP sunucusu.
 *        Dashboard üzerindeki CameraCard bileşeni doğrudan http://<IP>:81/stream
 *        adresine bağlanabilir.
 */

#include <Arduino.h>
#include "esp_camera.h"
#include "esp_http_server.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "config.h"

#define PART_BOUNDARY "123456789000000000000987654321"
static const char* STREAM_CONTENT_TYPE = "multipart/x-mixed-replace;boundary=" PART_BOUNDARY;
static const char* STREAM_BOUNDARY = "\r\n--" PART_BOUNDARY "\r\n";
static const char* STREAM_PART = "Content-Type: image/jpeg\r\nContent-Length: %u\r\n\r\n";

extern SemaphoreHandle_t gCameraMutex;
extern bool gCameraInitialized;

static httpd_handle_t sControlHttpd = NULL;
static httpd_handle_t sStreamHttpd = NULL;

static void addCorsHeaders(httpd_req_t* req) {
  httpd_resp_set_hdr(req, "Access-Control-Allow-Origin", "*");
}

static esp_err_t healthHandler(httpd_req_t* req) {
  addCorsHeaders(req);
  httpd_resp_set_type(req, "application/json");
  char buf[128];
  snprintf(buf, sizeof(buf), "{\"camera_ok\":%s,\"stream_port\":%d}",
           gCameraInitialized ? "true" : "false", CAMERA_HTTP_STREAM_PORT);
  return httpd_resp_send(req, buf, HTTPD_RESP_USE_STRLEN);
}

static esp_err_t captureHandler(httpd_req_t* req) {
  addCorsHeaders(req);
  if (!gCameraInitialized) {
    httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, "Kamera hazir degil");
    return ESP_FAIL;
  }

  if (xSemaphoreTake(gCameraMutex, pdMS_TO_TICKS(500)) != pdTRUE) {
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

static esp_err_t streamHandler(httpd_req_t* req) {
  addCorsHeaders(req);
  if (!gCameraInitialized) {
    httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, "Kamera baslatilamadi");
    return ESP_FAIL;
  }

  esp_err_t res = httpd_resp_set_type(req, STREAM_CONTENT_TYPE);
  if (res != ESP_OK) return res;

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
    if (res == ESP_OK) {
      res = httpd_resp_send_chunk(req, partBuf, hlen);
    }
    if (res == ESP_OK) {
      res = httpd_resp_send_chunk(req, (const char*)fb->buf, fb->len);
    }

    esp_camera_fb_return(fb);
    xSemaphoreGive(gCameraMutex);

    if (res != ESP_OK) {
      break;
    }
    vTaskDelay(pdMS_TO_TICKS(60)); // ~15 FPS, çıkarım görevine zaman bırakır
  }
  return res;
}

inline void startCameraWebServer() {
  httpd_config_t config = HTTPD_DEFAULT_CONFIG();
  config.server_port = CAMERA_HTTP_CONTROL_PORT;
  config.ctrl_port = 32768;

  httpd_uri_t captureUri = {
    .uri = "/capture",
    .method = HTTP_GET,
    .handler = captureHandler,
    .user_ctx = NULL
  };
  httpd_uri_t healthUri = {
    .uri = "/health",
    .method = HTTP_GET,
    .handler = healthHandler,
    .user_ctx = NULL
  };

  if (httpd_start(&sControlHttpd, &config) == ESP_OK) {
    httpd_register_uri_handler(sControlHttpd, &captureUri);
    httpd_register_uri_handler(sControlHttpd, &healthUri);
  }

  httpd_config_t streamConfig = HTTPD_DEFAULT_CONFIG();
  streamConfig.server_port = CAMERA_HTTP_STREAM_PORT;
  streamConfig.ctrl_port = 32769;

  httpd_uri_t streamUri = {
    .uri = "/stream",
    .method = HTTP_GET,
    .handler = streamHandler,
    .user_ctx = NULL
  };

  if (httpd_start(&sStreamHttpd, &streamConfig) == ESP_OK) {
    httpd_register_uri_handler(sStreamHttpd, &streamUri);
  }
}

#endif // TICKTRAP_CAMERA_SERVER_H
