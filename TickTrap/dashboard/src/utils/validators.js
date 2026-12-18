/**
 * @file validators.js
 * @description Dashboard tarafında gelen ve gönderilen tüm MQTT JSON mesajlarını
 * doğrulayan fonksiyonlar. Bozuk verilerin arayüzü çökertmesini önler.
 */

import { GATE_STATES, VISION_LABELS } from '../services/topicRegistry.js';

const VALID_GATE_VALUES = Object.values(GATE_STATES);
const VALID_VISION_VALUES = Object.values(VISION_LABELS);

export function safeJsonParse(raw) {
  try {
    const text = typeof raw === 'string' ? raw : new TextDecoder().decode(raw);
    const parsed = JSON.parse(text);
    if (parsed === null || typeof parsed !== 'object' || Array.isArray(parsed)) {
      return { ok: false, data: null, error: 'JSON nesnesi bekleniyordu' };
    }
    return { ok: true, data: parsed, error: null };
  } catch (err) {
    return { ok: false, data: null, error: `Bozuk JSON formatı: ${err.message}` };
  }
}

function isFiniteNum(val) {
  return typeof val === 'number' && Number.isFinite(val);
}

export function validateSystemStatus(data) {
  if (!data || typeof data !== 'object') return { valid: false, error: 'Nesne değil' };
  if (typeof data.online !== 'boolean') return { valid: false, error: 'online boolean olmalı' };
  if (typeof data.ip !== 'string' || !data.ip.trim()) return { valid: false, error: 'ip geçersiz' };
  if (!isFiniteNum(data.rssi)) return { valid: false, error: 'rssi sayı olmalı' };
  return { valid: true, error: null };
}

export function validateTelemetryTemp(data) {
  if (!data || typeof data !== 'object') return { valid: false, error: 'Nesne değil' };
  const tempOk = data.temp_c === null || (isFiniteNum(data.temp_c) && data.temp_c > -55 && data.temp_c < 125);
  if (!tempOk) return { valid: false, error: 'temp_c geçersiz' };
  if (typeof data.heater_on !== 'boolean') return { valid: false, error: 'heater_on boolean olmalı' };
  if (typeof data.safety_cutoff !== 'boolean') return { valid: false, error: 'safety_cutoff boolean olmalı' };
  if (!Number.isInteger(data.ts) || data.ts <= 0) return { valid: false, error: 'ts Unix timestamp olmalı' };
  return { valid: true, error: null };
}

export function validateVisionDecision(data) {
  if (!data || typeof data !== 'object') return { valid: false, error: 'Nesne değil' };
  if (!VALID_VISION_VALUES.includes(data.label)) {
    return { valid: false, error: 'label yalnızca tick veya not_tick olabilir' };
  }
  if (!isFiniteNum(data.confidence) || data.confidence < 0 || data.confidence > 1) {
    return { valid: false, error: 'confidence 0-1 aralığında olmalıdır' };
  }
  if (!Number.isInteger(data.ts) || data.ts <= 0) return { valid: false, error: 'ts Unix timestamp olmalı' };
  return { valid: true, error: null };
}

export function validateGateState(data) {
  if (!data || typeof data !== 'object') return { valid: false, error: 'Nesne değil' };
  if (!VALID_GATE_VALUES.includes(data.state)) {
    return { valid: false, error: `Geçersiz kapı durumu: ${data.state}` };
  }
  if (typeof data.message !== 'string' || !data.message.trim()) {
    return { valid: false, error: 'message boş olamaz' };
  }
  if (!Number.isInteger(data.ts) || data.ts <= 0) return { valid: false, error: 'ts Unix timestamp olmalı' };
  return { valid: true, error: null };
}

export function validateGateCommand(data) {
  if (!data || typeof data !== 'object') return { valid: false, error: 'Nesne değil' };
  if (data.gate !== 1 && data.gate !== 2) return { valid: false, error: 'gate 1 veya 2 olmalı' };
  if (data.action !== 'trigger') return { valid: false, error: 'action trigger olmalı' };
  return { valid: true, error: null };
}
