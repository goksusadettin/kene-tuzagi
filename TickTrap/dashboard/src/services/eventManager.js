/**
 * @file eventManager.js
 * @description Telemetri, yapay zekâ kararı, kapı olayları ve bağlantı olaylarını
 * birbirinden ayırarak işleyen ve son 200 olayı tutan Live Log yöneticisi.
 */

import { TOPICS } from './topicRegistry.js';
import {
  safeJsonParse,
  validateSystemStatus,
  validateTelemetryTemp,
  validateVisionDecision,
  validateGateState,
} from '../utils/validators.js';
import { formatConfidencePercent } from '../utils/formatters.js';

export const MAX_LOG_ITEMS = 200;

export const LOG_CATEGORIES = Object.freeze({
  ALL: 'all',
  SYSTEM: 'system',
  TELEMETRY: 'telemetry',
  VISION: 'vision',
  GATE: 'gate',
  ERROR: 'error',
});

let logSeq = 0;

/**
 * Yeni bir Live Log kaydı üretir.
 * @param {'system'|'telemetry'|'vision'|'gate'|'error'} category
 * @param {'info'|'success'|'warning'|'danger'} severity
 * @param {string} title
 * @param {string} [detail]
 * @param {number} [unixTs]
 */
export function createLogEntry(category, severity, title, detail = '', unixTs = null) {
  logSeq += 1;
  const nowSec = Math.floor(Date.now() / 1000);
  return {
    id: `${Date.now()}-${logSeq}`,
    category,
    severity,
    title,
    detail,
    ts: unixTs || nowSec,
  };
}

/**
 * Listeye yeni log ekler (en yeni üstte) ve bellekte en fazla 200 kayıt tutar.
 */
export function prependLog(logs, entry) {
  const next = [entry, ...logs];
  return next.length > MAX_LOG_ITEMS ? next.slice(0, MAX_LOG_ITEMS) : next;
}

/**
 * Gelen ham MQTT mesajını doğrular ve ilgili durum güncellemesi ile log olaylarına ayırır.
 * Telemetri, karar ve kapı olayları birbirinden izole şekilde döndürülür.
 */
export function processMqttPacket(topic, rawPayload, prevContext = {}) {
  const parsed = safeJsonParse(rawPayload);
  if (!parsed.ok) {
    return {
      kind: 'invalid',
      logs: [
        createLogEntry(
          LOG_CATEGORIES.ERROR,
          'danger',
          'Geçersiz JSON mesajı engellendi',
          `${topic} -> ${parsed.error}`
        ),
      ],
    };
  }

  const data = parsed.data;

  switch (topic) {
    case TOPICS.SYSTEM_STATUS: {
      const check = validateSystemStatus(data);
      if (!check.valid) {
        return {
          kind: 'invalid',
          logs: [
            createLogEntry(LOG_CATEGORIES.ERROR, 'warning', 'Geçersiz sistem durum mesajı', check.error),
          ],
        };
      }
      const logs = [];
      if (prevContext.deviceOnline !== data.online) {
        if (data.online) {
          logs.push(
            createLogEntry(
              LOG_CATEGORIES.SYSTEM,
              'success',
              'Sistem bağlandı',
              `IP: ${data.ip} | RSSI: ${data.rssi} dBm${data.source === 'simulator' ? ' (Simülatör)' : ''}`,
              data.ts
            )
          );
        } else {
          logs.push(
            createLogEntry(
              LOG_CATEGORIES.SYSTEM,
              'warning',
              'Sistem bağlantısı kesildi',
              `Son bilinen IP: ${data.ip}`,
              data.ts
            )
          );
        }
      }
      return { kind: 'system_status', data, logs };
    }

    case TOPICS.TELEMETRY_TEMP: {
      const check = validateTelemetryTemp(data);
      if (!check.valid) {
        return {
          kind: 'invalid',
          logs: [
            createLogEntry(LOG_CATEGORIES.ERROR, 'warning', 'Geçersiz sıcaklık telemetrisi', check.error),
          ],
        };
      }
      const logs = [];
      const overLimit = typeof data.temp_c === 'number' && data.temp_c >= 45;

      if (data.sensor_error || data.temp_c === null) {
        logs.push(
          createLogEntry(
            LOG_CATEGORIES.ERROR,
            'danger',
            'Sensör okuma hatası – Isıtıcı kapatıldı',
            'DS18B20 verisi alınamadı, MOSFET güvenli kapalı konumda.',
            data.ts
          )
        );
      } else if (data.safety_cutoff || overLimit) {
        if (!prevContext.safetyCutoff) {
          logs.push(
            createLogEntry(
              LOG_CATEGORIES.ERROR,
              'danger',
              'Güvenlik kesmesi aktif oldu',
              `Sıcaklık ${data.temp_c.toFixed(1)} °C (45 °C sınırı aşıldı) – Isıtıcı kapatıldı!`,
              data.ts
            )
          );
        }
      } else {
        logs.push(
          createLogEntry(
            LOG_CATEGORIES.TELEMETRY,
            'info',
            'Sıcaklık güncellendi',
            `${data.temp_c.toFixed(1)} °C | Isıtıcı: ${data.heater_on ? 'Açık' : 'Kapalı'}`,
            data.ts
          )
        );
      }
      return { kind: 'telemetry_temp', data, logs };
    }

    case TOPICS.VISION_DECISION: {
      const check = validateVisionDecision(data);
      if (!check.valid) {
        return {
          kind: 'invalid',
          logs: [
            createLogEntry(LOG_CATEGORIES.ERROR, 'warning', 'Geçersiz sınıflandırma mesajı', check.error),
          ],
        };
      }
      const pct = formatConfidencePercent(data.confidence);
      const isTick = data.label === 'tick';
      const logs = [
        createLogEntry(
          LOG_CATEGORIES.VISION,
          isTick ? 'danger' : 'success',
          isTick ? 'Kene tespit edildi' : 'Kene tespit edilmedi',
          `Etiket: ${data.label} | Güven skoru: ${pct}${data.simulated ? ' (Simülasyon)' : ''}`,
          data.ts
        ),
      ];
      return { kind: 'vision_decision', data, logs };
    }

    case TOPICS.GATE_1_STATE:
    case TOPICS.GATE_2_STATE: {
      const gateId = topic === TOPICS.GATE_1_STATE ? 1 : 2;
      const check = validateGateState(data);
      if (!check.valid) {
        return {
          kind: 'invalid',
          logs: [
            createLogEntry(
              LOG_CATEGORIES.ERROR,
              'warning',
              `${gateId}. Kapı geçersiz durum mesajı`,
              check.error
            ),
          ],
        };
      }

      const prefix = gateId === 1 ? 'Birinci kapı' : 'İkinci kapı';
      let logTitle = data.message;
      let severity = 'info';

      if (data.event === 'command_rejected') {
        logTitle = `${prefix} komutu engellendi`;
        severity = 'warning';
      } else {
        switch (data.state) {
          case 'opening':
            logTitle = `${prefix} açılıyor`;
            severity = 'warning';
            break;
          case 'open':
            logTitle = `${prefix} açıldı`;
            severity = 'success';
            break;
          case 'closing':
            logTitle = `${prefix} kapanıyor`;
            severity = 'warning';
            break;
          case 'closed':
            logTitle = `${prefix} kapandı`;
            severity = 'info';
            break;
          default:
            break;
        }
      }

      const logs = [
        createLogEntry(LOG_CATEGORIES.GATE, severity, logTitle, data.message, data.ts),
      ];
      return { kind: 'gate_state', gateId, data, logs };
    }

    default:
      return { kind: 'ignored', logs: [] };
  }
}
