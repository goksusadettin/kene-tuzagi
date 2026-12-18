/**
 * @file sensorSimulator.js
 * @description DS18B20 sıcaklık sensörü ve AOD4184 MOSFET ısıtıcı simülatörü.
 * - Normal çalışma aralığı: 36.5°C – 37.8°C
 * - Hedef sıcaklık: 37.0°C (histerezis: 36.85°C altı ısıtıcı AÇ, 37.25°C üstü ısıtıcı KAPAT)
 * - Güvenlik üst sınırı: 45.0°C (aşılırsa safety_cutoff = true ve ısıtıcı kesin kapatılır)
 * - Sensör hatası simülasyonu: temp_c = null, heater_on = false, sensor_error = true
 */

import { TOPICS, nowUnix } from './topics.js';

export class SensorSimulator {
  /**
   * @param {object} options
   * @param {(topic: string, payload: object, opts?: object) => boolean} options.publish
   * @param {number} [options.intervalMs=3000]
   * @param {(msg: string) => void} [options.logger=console.log]
   */
  constructor(options) {
    this.publish = options.publish;
    this.intervalMs = options.intervalMs ?? 3000;
    this.log = options.logger || ((msg) => console.log(msg));

    this.currentTemp = 36.8;
    this.heaterOn = true;
    this.safetyCutoff = false;
    this.overheatMode = false;
    this.sensorErrorMode = false;
    this.timer = null;

    this.targetTemp = 37.0;
    this.hysteresisLow = 36.85;
    this.hysteresisHigh = 37.25;
    this.safetyLimit = 45.0;
    this.normalMin = 36.5;
    this.normalMax = 37.8;
  }

  /**
   * 3 saniyelik periyodik telemetri yayınını başlatır.
   */
  start() {
    if (this.timer) return;
    this.step();
    this.timer = setInterval(() => {
      this.step();
    }, this.intervalMs);
  }

  /**
   * Zamanlayıcıyı durdurur ve temizler.
   */
  stop() {
    if (this.timer) {
      clearInterval(this.timer);
      this.timer = null;
    }
  }

  /**
   * 45°C üzeri aşırı sıcaklık hata senaryosunu açar/kapatır.
   */
  toggleOverheatSimulation() {
    this.overheatMode = !this.overheatMode;
    if (this.overheatMode) {
      this.sensorErrorMode = false;
      this.currentTemp = 46.2;
      this.log('[SENSÖR SİM] Aşırı sıcaklık senaryosu AKTİF (46.2°C -> Güvenlik kesmesi bekleniyor)');
    } else {
      this.currentTemp = 37.0;
      this.safetyCutoff = false;
      this.log('[SENSÖR SİM] Aşırı sıcaklık senaryosu KAPATILDI (Normal 37.0°C rejimi)');
    }
    return this.step();
  }

  /**
   * DS18B20 okuma hatası senaryosunu açar/kapatır.
   */
  toggleSensorErrorSimulation() {
    this.sensorErrorMode = !this.sensorErrorMode;
    if (this.sensorErrorMode) {
      this.overheatMode = false;
      this.log('[SENSÖR SİM] DS18B20 sensör okuma hatası AKTİF (Isıtıcı güvenlik için kapatılıyor)');
    } else {
      this.currentTemp = 36.9;
      this.safetyCutoff = false;
      this.log('[SENSÖR SİM] DS18B20 sensör hatası GİDERİLDİ');
    }
    return this.step();
  }

  /**
   * Tek bir fiziksel simülasyon adımı çalıştırır ve MQTT telemetrisi yayınlar.
   */
  step() {
    // 1. Sensör hatası kontrolü (en yüksek öncelik: ısıtıcı kesin kapalı)
    if (this.sensorErrorMode) {
      this.heaterOn = false;
      this.safetyCutoff = true;
      const payload = {
        temp_c: null,
        heater_on: false,
        safety_cutoff: true,
        sensor_error: true,
        ts: nowUnix(),
      };
      this.publish(TOPICS.TELEMETRY_TEMP, payload, { qos: 0 });
      return payload;
    }

    // 2. Fiziksel sıcaklık değişimini hesapla
    const jitter = (Math.random() - 0.5) * 0.08; // ±0.04°C gerçekçi sensör gürültüsü
    if (this.overheatMode) {
      this.currentTemp = Math.min(48.5, Math.max(45.3, this.currentTemp + jitter));
    } else {
      const drift = this.heaterOn ? 0.09 : -0.07;
      this.currentTemp = this.currentTemp + drift + jitter;
      this.currentTemp = Math.min(this.normalMax, Math.max(this.normalMin, this.currentTemp));
    }

    const roundedTemp = Math.round(this.currentTemp * 10) / 10;

    // 3. Güvenlik üst sınırı (45°C) ve histerezis kontrolü
    if (roundedTemp >= this.safetyLimit) {
      this.safetyCutoff = true;
      this.heaterOn = false;
    } else {
      this.safetyCutoff = false;
      if (roundedTemp <= this.hysteresisLow) {
        this.heaterOn = true;
      } else if (roundedTemp >= this.hysteresisHigh) {
        this.heaterOn = false;
      }
    }

    const payload = {
      temp_c: roundedTemp,
      heater_on: this.heaterOn,
      safety_cutoff: this.safetyCutoff,
      sensor_error: false,
      ts: nowUnix(),
    };

    this.publish(TOPICS.TELEMETRY_TEMP, payload, { qos: 0 });
    return payload;
  }
}
