/**
 * @file topicRegistry.js
 * @description Dashboard modülü için merkezi MQTT topic sözleşmesi.
 * mqtt/topics.md, simulator/src/topics.js ve firmware/config.h ile birebir aynıdır.
 */

export const TOPICS = Object.freeze({
  SYSTEM_STATUS: 'ticktrap/system/status',
  TELEMETRY_TEMP: 'ticktrap/telemetry/temp',
  VISION_DECISION: 'ticktrap/vision/decision',
  GATE_1_STATE: 'ticktrap/gate/1/state',
  GATE_2_STATE: 'ticktrap/gate/2/state',
  GATE_COMMAND: 'ticktrap/gate/command',
});

export const SUBSCRIBED_TOPICS = Object.freeze([
  TOPICS.SYSTEM_STATUS,
  TOPICS.TELEMETRY_TEMP,
  TOPICS.VISION_DECISION,
  TOPICS.GATE_1_STATE,
  TOPICS.GATE_2_STATE,
]);

export const GATE_STATES = Object.freeze({
  OPENING: 'opening',
  OPEN: 'open',
  CLOSING: 'closing',
  CLOSED: 'closed',
});

export const MOVING_GATE_STATES = Object.freeze([
  GATE_STATES.OPENING,
  GATE_STATES.CLOSING,
]);

export const VISION_LABELS = Object.freeze({
  TICK: 'tick',
  NOT_TICK: 'not_tick',
});

export const DEFAULT_WS_BROKER_URL =
  import.meta.env?.VITE_MQTT_WS_URL || 'ws://127.0.0.1:9001';

// 12 saniye boyunca telemetri alınmazsa veriler bayat (stale) kabul edilir
export const TELEMETRY_STALE_MS = 12000;
