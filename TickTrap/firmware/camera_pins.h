#ifndef TICKTRAP_CAMERA_PINS_H
#define TICKTRAP_CAMERA_PINS_H

#include "config.h"

/**
 * @file camera_pins.h
 * @brief ESP32-S3 N16R8 + OV2640 Kameralı Geliştirme Kartı (Robolink / ESP32-S3-EYE /
 *        Freenove ESP32-S3-WROOM CAM uyumlu klon) kamera DVP pin tanımları.
 *
 * UYARI / DOĞRULAMA NOTU:
 * Bu pin eşlemesi satıcı kaynaklarında belirtilen standart CAMERA_MODEL_ESP32S3_EYE
 * düzenine dayanmaktadır. Piyasadaki ESP32-S3 N16R8 kamera kartlarının büyük çoğunluğu
 * bu şemayı kullanır; ancak üretici revizyonu farklarına karşı kart elinize ulaştığında
 * arka yüzdeki ipek baskı (silkscreen) veya satıcı şeması ile ilk açılışta doğrulayın.
 */

// Kart profilini seçin (varsayılan: Robolink ESP32-S3 N16R8 OV2640 / ESP32-S3-EYE düzeni)
#define CAMERA_BOARD_ESP32S3_N16R8_CAM

#if defined(CAMERA_BOARD_ESP32S3_N16R8_CAM)
  #define PWDN_GPIO_NUM     -1
  #define RESET_GPIO_NUM    -1
  #define XCLK_GPIO_NUM     15
  #define SIOD_GPIO_NUM     4     // SCCB / I2C SDA
  #define SIOC_GPIO_NUM     5     // SCCB / I2C SCL

  #define Y9_GPIO_NUM       16    // D7
  #define Y8_GPIO_NUM       17    // D6
  #define Y7_GPIO_NUM       18    // D5
  #define Y6_GPIO_NUM       12    // D4
  #define Y5_GPIO_NUM       10    // D3
  #define Y4_GPIO_NUM       8     // D2
  #define Y3_GPIO_NUM       9     // D1
  #define Y2_GPIO_NUM       11    // D0

  #define VSYNC_GPIO_NUM    6
  #define HREF_GPIO_NUM     7
  #define PCLK_GPIO_NUM     13
#else
  #error "Lütfen camera_pins.h içinde geçerli bir ESP32-S3 kamera kartı profili seçin!"
#endif

// =============================================================================
// DERLEME ZAMANI PİN ÇAKIŞMA DOĞRULAMASI (GPIO 1, GPIO 2, GPIO 21 KORUMASI)
// =============================================================================
#define IS_CAM_PIN(p) ( \
  (p) == XCLK_GPIO_NUM  || (p) == SIOD_GPIO_NUM || (p) == SIOC_GPIO_NUM || \
  (p) == Y9_GPIO_NUM    || (p) == Y8_GPIO_NUM   || (p) == Y7_GPIO_NUM   || \
  (p) == Y6_GPIO_NUM    || (p) == Y5_GPIO_NUM   || (p) == Y4_GPIO_NUM   || \
  (p) == Y3_GPIO_NUM    || (p) == Y2_GPIO_NUM   || (p) == VSYNC_GPIO_NUM || \
  (p) == HREF_GPIO_NUM  || (p) == PCLK_GPIO_NUM || (p) == PWDN_GPIO_NUM || \
  (p) == RESET_GPIO_NUM )

static_assert(!IS_CAM_PIN(PIN_DS18B20),       "ÇAKIŞMA: DS18B20 pini (GPIO 1) kamera pinleriyle çakışıyor!");
static_assert(!IS_CAM_PIN(PIN_HEATER_MOSFET), "ÇAKIŞMA: MOSFET pini (GPIO 2) kamera pinleriyle çakışıyor!");
static_assert(!IS_CAM_PIN(PIN_SERVO_SG90),    "ÇAKIŞMA: SG90 Servo pini (GPIO 21) kamera pinleriyle çakışıyor!");

#endif // TICKTRAP_CAMERA_PINS_H
