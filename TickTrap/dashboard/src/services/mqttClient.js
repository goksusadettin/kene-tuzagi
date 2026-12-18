/**
 * @file mqttClient.js
 * @description Tarayıcı tabanlı MQTT over WebSocket istemci servisi (ws://localhost:9001).
 * Otomatik yeniden bağlanma, bağlantı durumu bildirimleri ve doğrulanmış kapı komutu
 * gönderimini yönetir.
 */

import mqtt from 'mqtt';
import {
  DEFAULT_WS_BROKER_URL,
  SUBSCRIBED_TOPICS,
  TOPICS,
} from './topicRegistry.js';
import { validateGateCommand } from '../utils/validators.js';

export function createDashboardMqttService({
  brokerUrl = DEFAULT_WS_BROKER_URL,
  onStatusChange,
  onMessage,
  onError,
}) {
  const clientId = `ticktrap-web-${Math.random().toString(16).slice(2, 8)}`;

  const client = mqtt.connect(brokerUrl, {
    clientId,
    clean: true,
    reconnectPeriod: 2500,
    connectTimeout: 5000,
  });

  client.on('connect', () => {
    onStatusChange?.('connected');
    client.subscribe([...SUBSCRIBED_TOPICS], { qos: 1 }, (err) => {
      if (err) {
        onError?.(`Topic abonelik hatası: ${err.message}`);
      }
    });
  });

  client.on('reconnect', () => {
    onStatusChange?.('reconnecting');
  });

  client.on('offline', () => {
    onStatusChange?.('offline');
  });

  client.on('close', () => {
    onStatusChange?.('disconnected');
  });

  client.on('error', (err) => {
    onError?.(err?.message || 'Bilinmeyen MQTT bağlantı hatası');
  });

  client.on('message', (topic, payload) => {
    onMessage?.(topic, payload);
  });

  /**
   * Manuel kapı tetikleme komutu gönderir.
   * @param {1|2} gate
   * @returns {Promise<{ sent: boolean, error?: string }>}
   */
  function sendGateCommand(gate) {
    if (!client.connected) {
      return Promise.resolve({ sent: false, error: 'MQTT broker bağlantısı yok' });
    }
    const payload = {
      gate,
      action: 'trigger',
    };
    const check = validateGateCommand(payload);
    if (!check.valid) {
      return Promise.resolve({ sent: false, error: check.error });
    }
    return new Promise((resolve) => {
      client.publish(TOPICS.GATE_COMMAND, JSON.stringify(payload), { qos: 1, retain: false }, (err) => {
        if (err) {
          resolve({ sent: false, error: err.message });
        } else {
          resolve({ sent: true });
        }
      });
    });
  }

  function destroy() {
    client.removeAllListeners();
    client.end(true);
  }

  return {
    client,
    brokerUrl,
    sendGateCommand,
    destroy,
  };
}
