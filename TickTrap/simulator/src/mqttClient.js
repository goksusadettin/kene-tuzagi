/**
 * @file mqttClient.js
 * @description Simülatör için MQTT bağlantı yöneticisi.
 * Otomatik yeniden bağlanma, Last Will (LWT), şema doğrulamalı yayınlama ve
 * gerçek ESP32-S3 cihazıyla aynı anda kontrol yayınlamayı önleyen çakışma
 * korumasını içerir.
 */

import mqtt from 'mqtt';
import { EventEmitter } from 'node:events';
import { TOPICS, SOURCES, nowUnix } from './topics.js';
import {
  safeJsonParse,
  validateSystemStatus,
  validateTelemetryTemp,
  validateVisionDecision,
  validateGateState,
  validateGateCommand,
} from './validators.js';

const TOPIC_VALIDATORS = {
  [TOPICS.SYSTEM_STATUS]: validateSystemStatus,
  [TOPICS.TELEMETRY_TEMP]: validateTelemetryTemp,
  [TOPICS.VISION_DECISION]: validateVisionDecision,
  [TOPICS.GATE_1_STATE]: validateGateState,
  [TOPICS.GATE_2_STATE]: validateGateState,
  [TOPICS.GATE_COMMAND]: validateGateCommand,
};

export class SimulatorMqttClient extends EventEmitter {
  /**
   * @param {object} options
   * @param {string} [options.brokerUrl='mqtt://localhost:1883']
   * @param {string} [options.ip='127.0.0.1']
   * @param {(msg: string) => void} [options.logger=console.log]
   */
  constructor(options = {}) {
    super();
    this.brokerUrl = options.brokerUrl || process.env.MQTT_URL || 'ws://127.0.0.1:9001';
    this.ip = options.ip || '127.0.0.1';
    this.log = options.logger || ((msg) => console.log(msg));
    this.client = null;
    this.connected = false;
    this.passiveDueToHardware = false;
    this.clientId = `ticktrap-simulator-${Math.random().toString(16).slice(2, 8)}`;
  }

  /**
   * Broker bağlantısını başlatır, LWT ayarlar ve gerekli topic'lere abone olur.
   */
  connect() {
    const willPayload = JSON.stringify({
      online: false,
      ip: this.ip,
      rssi: -100,
      source: SOURCES.SIMULATOR,
      ts: nowUnix(),
    });

    this.client = mqtt.connect(this.brokerUrl, {
      clientId: this.clientId,
      clean: true,
      reconnectPeriod: 2000,
      connectTimeout: 5000,
      will: {
        topic: TOPICS.SYSTEM_STATUS,
        payload: willPayload,
        qos: 1,
        retain: true,
      },
    });

    this.client.on('connect', () => {
      this.connected = true;
      this.log(`[MQTT] Broker bağlantısı kuruldu (${this.brokerUrl})`);

      // Önce system/status'e abone olup gerçek donanım aktif mi kontrol et, ayrıca komutları dinle
      this.client.subscribe([TOPICS.SYSTEM_STATUS, TOPICS.GATE_COMMAND], { qos: 1 }, (err) => {
        if (err) {
          this.log(`[MQTT] Abonelik hatası: ${err.message}`);
          return;
        }
        // Kısa bir gecikmeyle retained cihaz mesajı gelmediyse çevrimiçi durumu yayınla
        setTimeout(() => {
          if (this.connected && !this.passiveDueToHardware) {
            this.publishStatus(true);
            this.emit('ready');
          }
        }, 150);
      });

      this.emit('connect');
    });

    this.client.on('reconnect', () => {
      this.log('[MQTT] Yeniden bağlanılıyor...');
      this.emit('reconnect');
    });

    this.client.on('offline', () => {
      this.connected = false;
      this.log('[MQTT] Bağlantı çevrimdışı oldu.');
      this.emit('offline');
    });

    this.client.on('close', () => {
      this.connected = false;
      this.emit('close');
    });

    this.client.on('error', (err) => {
      this.log(`[MQTT] Bağlantı hatası: ${err.message}`);
      this.emit('mqtt_error', err);
    });

    this.client.on('message', (topic, messageBuffer) => {
      this._handleIncomingMessage(topic, messageBuffer);
    });
  }

  _handleIncomingMessage(topic, messageBuffer) {
    const parsed = safeJsonParse(messageBuffer);
    if (!parsed.ok) {
      this.log(`[MQTT] UYARI (${topic}): Bozuk JSON yoksayıldı -> ${parsed.error}`);
      this.emit('invalid_message', { topic, error: parsed.error });
      return;
    }

    const data = parsed.data;

    if (topic === TOPICS.SYSTEM_STATUS) {
      const check = validateSystemStatus(data);
      if (!check.valid) {
        this.log(`[MQTT] UYARI (${topic}): Geçersiz durum şeması -> ${check.error}`);
        return;
      }
      // Çakışma önleme (Kural 10): Gerçek ESP32 cihazı çevrimiçiyse simülatör yayın yapmayı durdurur
      if (data.source === SOURCES.DEVICE && data.online === true) {
        if (!this.passiveDueToHardware) {
          this.passiveDueToHardware = true;
          this.log(
            `[ÇAKIŞMA ÖNLEME] Gerçek ESP32-S3 cihazı (${data.ip}) aktif algılandı! Simülatör pasif moda geçti.`
          );
          this.emit('hardware_takeover', data);
        }
      } else if (data.source === SOURCES.DEVICE && data.online === false && this.passiveDueToHardware) {
        this.passiveDueToHardware = false;
        this.log('[ÇAKIŞMA ÖNLEME] Gerçek cihaz çevrimdışı oldu. Simülatör tekrar aktif.');
        this.publishStatus(true);
        this.emit('hardware_released');
      }
      return;
    }

    if (topic === TOPICS.GATE_COMMAND) {
      if (this.passiveDueToHardware) {
        return; // Gerçek cihaz varken komutları gerçek cihaz işler
      }
      const check = validateGateCommand(data);
      if (!check.valid) {
        this.log(`[MQTT] UYARI (${topic}): Geçersiz kapı komutu reddedildi -> ${check.error}`);
        this.emit('invalid_command', { payload: data, error: check.error });
        return;
      }
      this.emit('gate_command', data);
    }
  }

  /**
   * Mesajı şema doğrulamasından geçirerek MQTT üzerinden yayınlar.
   * @param {string} topic
   * @param {object} payload
   * @param {{ retain?: boolean, qos?: 0|1|2, allowWhenPassive?: boolean }} [opts]
   * @returns {boolean}
   */
  publishValidated(topic, payload, opts = {}) {
    if (!this.client || !this.connected) {
      return false;
    }
    if (this.passiveDueToHardware && !opts.allowWhenPassive) {
      return false;
    }

    const enriched = {
      ...payload,
      source: payload.source || SOURCES.SIMULATOR,
    };

    const validator = TOPIC_VALIDATORS[topic];
    if (validator) {
      const check = validator(enriched);
      if (!check.valid) {
        this.log(`[MQTT] YAYIN ENGELLENDİ (${topic}): ${check.error}`);
        return false;
      }
    }

    const json = JSON.stringify(enriched);
    this.client.publish(topic, json, {
      qos: opts.qos ?? 1,
      retain: opts.retain ?? false,
    });
    return true;
  }

  /**
   * Cihaz/simülatör çevrimiçi veya çevrimdışı durum mesajını yayınlar.
   * @param {boolean} online
   */
  publishStatus(online) {
    const rssi = online ? -54 - Math.floor(Math.random() * 8) : -100;
    return this.publishValidated(
      TOPICS.SYSTEM_STATUS,
      {
        online,
        ip: this.ip,
        rssi,
        ts: nowUnix(),
      },
      { retain: true, qos: 1, allowWhenPassive: !online }
    );
  }

  /**
   * Bağlantıyı temiz şekilde kapatır (önce online: false yayınlar).
   */
  async disconnect() {
    if (!this.client) return;
    if (this.connected && !this.passiveDueToHardware) {
      const offlineMsg = JSON.stringify({
        online: false,
        ip: this.ip,
        rssi: -100,
        source: SOURCES.SIMULATOR,
        ts: nowUnix(),
      });
      await new Promise((resolve) => {
        this.client.publish(TOPICS.SYSTEM_STATUS, offlineMsg, { qos: 1, retain: true }, () => resolve());
      });
    }
    await new Promise((resolve) => {
      this.client.end(false, {}, () => resolve());
    });
    this.connected = false;
  }
}
