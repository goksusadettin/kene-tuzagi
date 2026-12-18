/**
 * @file gateController.js
 * @description SG90 servo motorlu iki kapı için asenkron durum makinesi.
 * Durum sırası: closed -> opening -> open -> closing -> closed
 * Donanımda GPIO 21 üzerindeki tek SG90 açı bölgeleriyle (90° nötr, 0° Kapı 1, 180° Kapı 2)
 * her iki kapıyı sürdüğü için, herhangi bir kapı hareket halindeyken gelen yeni
 * komutlar açıkça reddedilir (isMoving koruması).
 */

import { GATE_STATES, getGateStateTopic, nowUnix } from './topics.js';

export class GateController {
  /**
   * @param {object} options
   * @param {(topic: string, payload: object, opts?: object) => boolean} options.publish
   * @param {number} [options.openingMs=700] Açılma hareketi süresi (ms)
   * @param {number} [options.holdOpenMs=1500] Açık kalma bekleme süresi (ms)
   * @param {number} [options.closingMs=700] Kapanma hareketi süresi (ms)
   * @param {(msg: string) => void} [options.logger=console.log]
   */
  constructor(options) {
    this.publish = options.publish;
    this.openingMs = options.openingMs ?? 700;
    this.holdOpenMs = options.holdOpenMs ?? 1500;
    this.closingMs = options.closingMs ?? 700;
    this.log = options.logger || ((msg) => console.log(msg));

    this.gates = {
      1: { id: 1, state: GATE_STATES.CLOSED, isMoving: false, label: '1. Kapı' },
      2: { id: 2, state: GATE_STATES.CLOSED, isMoving: false, label: '2. Kapı' },
    };

    /** @type {Set<ReturnType<typeof setTimeout>>} */
    this.activeTimers = new Set();
    this.disposed = false;
  }

  /**
   * Herhangi bir kapının (veya paylaşımlı servonun) hareket halinde olup olmadığını döndürür.
   * @param {number} [gateId] Belirtilirse o kapıyı, belirtilmezse tüm sistemi kontrol eder
   */
  isMoving(gateId) {
    if (gateId !== undefined) {
      return Boolean(this.gates[gateId]?.isMoving);
    }
    return this.gates[1].isMoving || this.gates[2].isMoving;
  }

  /**
   * İlgili kapının anlık durumunu döndürür.
   * @param {1|2} gateId
   */
  getState(gateId) {
    return this.gates[gateId]?.state ?? GATE_STATES.CLOSED;
  }

  /**
   * Başlangıçta her iki kapının güvenli kapalı durumunu yayınlar.
   */
  publishInitialStates() {
    this._publishGateState(1, GATE_STATES.CLOSED, '1. Kapı kapalı', 'state_change');
    this._publishGateState(2, GATE_STATES.CLOSED, '2. Kapı kapalı', 'state_change');
  }

  /**
   * Tek bir kapı için tam açılma -> bekleme -> kapanma döngüsünü çalıştırır.
   * Kapı (veya ortak servo) meşgulse işlemi reddeder ve MQTT üzerinden bildirir.
   * @param {1|2} gateId
   * @returns {Promise<{ completed: boolean, rejectedReason?: string }>}
   */
  async runGateCycle(gateId) {
    const gate = this.gates[gateId];
    if (!gate) {
      throw new Error(`Geçersiz kapı: ${gateId}`);
    }

    if (this.disposed) {
      return { completed: false, rejectedReason: 'Denetleyici kapatıldı' };
    }

    // isMoving kontrolü: Hem kendi kapısı hem ortak fiziksel servo meşgul olmamalı
    if (this.isMoving()) {
      const busyGate = this.gates[1].isMoving ? 1 : 2;
      const reason = `${gate.label} komutu reddedildi: ${busyGate}. Kapı şu anda hareket halinde (${this.gates[busyGate].state})`;
      this.log(`[KAPI] ENGELLENDİ -> ${reason}`);
      this._publishGateState(gateId, gate.state, reason, 'command_rejected');
      return { completed: false, rejectedReason: reason };
    }

    gate.isMoving = true;

    try {
      // 1. OPENING
      this._setState(gateId, GATE_STATES.OPENING, `${gate.label} açılıyor`);
      await this._wait(this.openingMs);
      if (this.disposed) return { completed: false, rejectedReason: 'İptal edildi' };

      // 2. OPEN (bekleme süresi)
      this._setState(gateId, GATE_STATES.OPEN, `${gate.label} açıldı`);
      await this._wait(this.holdOpenMs);
      if (this.disposed) return { completed: false, rejectedReason: 'İptal edildi' };

      // 3. CLOSING
      this._setState(gateId, GATE_STATES.CLOSING, `${gate.label} kapanıyor`);
      await this._wait(this.closingMs);
      if (this.disposed) return { completed: false, rejectedReason: 'İptal edildi' };

      // 4. CLOSED
      this._setState(gateId, GATE_STATES.CLOSED, `${gate.label} kapalı`);
      return { completed: true };
    } finally {
      gate.isMoving = false;
    }
  }

  _setState(gateId, nextState, message) {
    const gate = this.gates[gateId];
    gate.state = nextState;
    this.log(`[KAPI ${gateId}] ${nextState.toUpperCase()} -> ${message}`);
    this._publishGateState(gateId, nextState, message, 'state_change');
  }

  _publishGateState(gateId, state, message, eventType) {
    const topic = getGateStateTopic(gateId);
    this.publish(
      topic,
      {
        state,
        message,
        event: eventType,
        ts: nowUnix(),
      },
      { qos: 1, retain: eventType === 'state_change' }
    );
  }

  _wait(ms) {
    return new Promise((resolve) => {
      const timer = setTimeout(() => {
        this.activeTimers.delete(timer);
        resolve();
      }, ms);
      this.activeTimers.add(timer);
    });
  }

  /**
   * Uygulama kapatılırken tüm bekleyen zamanlayıcıları temizler.
   */
  dispose() {
    this.disposed = true;
    for (const timer of this.activeTimers) {
      clearTimeout(timer);
    }
    this.activeTimers.clear();
    this.gates[1].isMoving = false;
    this.gates[2].isMoving = false;
  }
}
