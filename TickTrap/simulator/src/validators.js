/**
 * @file validators.js
 * @description MQTT JSON mesajlarının yayınlanmadan ve işlenmeden önce
 * şema doğrulamasını yapan yardımcı fonksiyonlar. Bozuk JSON verilerinin
 * uygulamayı çökertmesini engeller.
 */

import { VALID_GATE_STATES, VALID_VISION_LABELS } from './topics.js';

/**
 * Güvenli JSON ayrıştırma. Hata fırlatmaz, { ok, data, error } döndürür.
 * @param {Buffer|string} raw
 */
export function safeJsonParse(raw) {
  try {
    const str = Buffer.isBuffer(raw) ? raw.toString('utf8') : String(raw);
    const parsed = JSON.parse(str);
    if (parsed === null || typeof parsed !== 'object' || Array.isArray(parsed)) {
      return { ok: false, data: null, error: 'JSON kök elemanı nesne (object) olmalıdır' };
    }
    return { ok: true, data: parsed, error: null };
  } catch (err) {
    return { ok: false, data: null, error: `Geçersiz JSON: ${err.message}` };
  }
}

function isFiniteNumber(v) {
  return typeof v === 'number' && Number.isFinite(v);
}

function isValidUnixTs(ts) {
  return Number.isInteger(ts) && ts > 0;
}

/**
 * ticktrap/system/status doğrulaması
 */
export function validateSystemStatus(payload) {
  if (!payload || typeof payload !== 'object') {
    return { valid: false, error: 'Payload nesne değil' };
  }
  if (typeof payload.online !== 'boolean') {
    return { valid: false, error: '"online" alanı boolean olmalıdır' };
  }
  if (typeof payload.ip !== 'string' || payload.ip.trim().length === 0) {
    return { valid: false, error: '"ip" alanı boş olmayan string olmalıdır' };
  }
  if (!isFiniteNumber(payload.rssi)) {
    return { valid: false, error: '"rssi" alanı sayısal olmalıdır' };
  }
  return { valid: true, error: null };
}

/**
 * ticktrap/telemetry/temp doğrulaması
 * Not: Sensör hatası durumunda temp_c null olabilir (sensor_error: true ile).
 */
export function validateTelemetryTemp(payload) {
  if (!payload || typeof payload !== 'object') {
    return { valid: false, error: 'Payload nesne değil' };
  }
  const tempValid = payload.temp_c === null || (isFiniteNumber(payload.temp_c) && payload.temp_c > -55 && payload.temp_c < 125);
  if (!tempValid) {
    return { valid: false, error: '"temp_c" geçerli aralıkta sayı veya sensör hatasında null olmalıdır' };
  }
  if (typeof payload.heater_on !== 'boolean') {
    return { valid: false, error: '"heater_on" boolean olmalıdır' };
  }
  if (typeof payload.safety_cutoff !== 'boolean') {
    return { valid: false, error: '"safety_cutoff" boolean olmalıdır' };
  }
  if (!isValidUnixTs(payload.ts)) {
    return { valid: false, error: '"ts" geçerli bir Unix timestamp (tam sayı) olmalıdır' };
  }
  if (payload.safety_cutoff && payload.heater_on) {
    return { valid: false, error: 'Güvenlik ihlali: safety_cutoff aktifken heater_on true olamaz' };
  }
  if (payload.temp_c === null && payload.heater_on) {
    return { valid: false, error: 'Güvenlik ihlali: sensör verisi yokken heater_on true olamaz' };
  }
  return { valid: true, error: null };
}

/**
 * ticktrap/vision/decision doğrulaması
 */
export function validateVisionDecision(payload) {
  if (!payload || typeof payload !== 'object') {
    return { valid: false, error: 'Payload nesne değil' };
  }
  if (!VALID_VISION_LABELS.includes(payload.label)) {
    return { valid: false, error: '"label" yalnızca "tick" veya "not_tick" olabilir' };
  }
  if (!isFiniteNumber(payload.confidence) || payload.confidence < 0 || payload.confidence > 1) {
    return { valid: false, error: '"confidence" 0 ile 1 aralığında sayı olmalıdır' };
  }
  if (!isValidUnixTs(payload.ts)) {
    return { valid: false, error: '"ts" geçerli bir Unix timestamp olmalıdır' };
  }
  return { valid: true, error: null };
}

/**
 * ticktrap/gate/1/state ve ticktrap/gate/2/state doğrulaması
 */
export function validateGateState(payload) {
  if (!payload || typeof payload !== 'object') {
    return { valid: false, error: 'Payload nesne değil' };
  }
  if (!VALID_GATE_STATES.includes(payload.state)) {
    return { valid: false, error: `"state" geçersiz: ${payload.state}` };
  }
  if (typeof payload.message !== 'string' || payload.message.trim().length === 0) {
    return { valid: false, error: '"message" boş olmayan string olmalıdır' };
  }
  if (!isValidUnixTs(payload.ts)) {
    return { valid: false, error: '"ts" geçerli bir Unix timestamp olmalıdır' };
  }
  return { valid: true, error: null };
}

/**
 * ticktrap/gate/command doğrulaması
 */
export function validateGateCommand(payload) {
  if (!payload || typeof payload !== 'object') {
    return { valid: false, error: 'Payload nesne değil' };
  }
  if (payload.gate !== 1 && payload.gate !== 2) {
    return { valid: false, error: '"gate" yalnızca 1 veya 2 olabilir' };
  }
  if (payload.action !== 'trigger') {
    return { valid: false, error: '"action" yalnızca "trigger" olabilir' };
  }
  return { valid: true, error: null };
}
