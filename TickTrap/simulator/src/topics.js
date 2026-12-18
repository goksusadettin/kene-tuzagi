/**
 * @file topics.js
 * @description TickTrap merkezi MQTT topic tanımları ve sabit değerleri.
 * Bu dosya mqtt/topics.md, dashboard/src/services/topicRegistry.js ve
 * firmware/config.h ile birebir aynı sözleşmeyi uygular.
 */

export const TOPICS = Object.freeze({
  SYSTEM_STATUS: 'ticktrap/system/status',
  TELEMETRY_TEMP: 'ticktrap/telemetry/temp',
  VISION_DECISION: 'ticktrap/vision/decision',
  GATE_1_STATE: 'ticktrap/gate/1/state',
  GATE_2_STATE: 'ticktrap/gate/2/state',
  GATE_COMMAND: 'ticktrap/gate/command',
});

export const GATE_STATES = Object.freeze({
  OPENING: 'opening',
  OPEN: 'open',
  CLOSING: 'closing',
  CLOSED: 'closed',
});

export const VALID_GATE_STATES = Object.freeze([
  GATE_STATES.OPENING,
  GATE_STATES.OPEN,
  GATE_STATES.CLOSING,
  GATE_STATES.CLOSED,
]);

export const VISION_LABELS = Object.freeze({
  TICK: 'tick',
  NOT_TICK: 'not_tick',
});

export const VALID_VISION_LABELS = Object.freeze([
  VISION_LABELS.TICK,
  VISION_LABELS.NOT_TICK,
]);

export const SOURCES = Object.freeze({
  DEVICE: 'device',
  SIMULATOR: 'simulator',
});

/**
 * Verilen kapı numarası için durum topic adını döndürür.
 * @param {number} gateId 1 veya 2
 * @returns {string}
 */
export function getGateStateTopic(gateId) {
  if (gateId === 1) return TOPICS.GATE_1_STATE;
  if (gateId === 2) return TOPICS.GATE_2_STATE;
  throw new Error(`Geçersiz kapı numarası: ${gateId}`);
}

/**
 * Geçerli Unix saniye zaman damgasını döndürür.
 * @returns {number}
 */
export function nowUnix() {
  return Math.floor(Date.now() / 1000);
}
