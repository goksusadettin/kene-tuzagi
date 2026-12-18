/**
 * @file scenarioManager.js
 * @description Kene (tick) ve Kene Değil (not_tick) senaryolarını çakışmasız yürüten motor.
 * Kurallar:
 * - Aynı anda iki senaryo kesinlikle çalıştırılmaz.
 * - Devam eden senaryo veya manuel kapı hareketi sırasında yeni senaryo reddedilir.
 * - Kene senaryosu: tick kararı -> Yalnızca 1. Kapı açılır, bekler ve kapanır.
 * - Kene değil senaryosu: not_tick kararı -> 1. Kapı açılır/kapanır -> tamamlanınca 2. Kapı açılır/kapanır.
 */

import { VISION_LABELS } from './topics.js';

export const SCENARIO_STATUS = Object.freeze({
  IDLE: 'idle',
  RUNNING_TICK: 'running_tick',
  RUNNING_NOT_TICK: 'running_not_tick',
  RUNNING_MANUAL_GATE: 'running_manual_gate',
});

export class ScenarioManager {
  /**
   * @param {object} options
   * @param {import('./visionSimulator.js').VisionSimulator} options.vision
   * @param {import('./gateController.js').GateController} options.gates
   * @param {number} [options.interGateDelayMs=300] 1. kapı kapandıktan sonra 2. kapıya geçiş beklemesi
   * @param {(msg: string) => void} [options.logger=console.log]
   */
  constructor(options) {
    this.vision = options.vision;
    this.gates = options.gates;
    this.interGateDelayMs = options.interGateDelayMs ?? 300;
    this.log = options.logger || ((msg) => console.log(msg));

    this.status = SCENARIO_STATUS.IDLE;
    /** @type {Set<ReturnType<typeof setTimeout>>} */
    this.timers = new Set();
    this.disposed = false;
  }

  /**
   * Aktif bir senaryonun veya kapı hareketinin devam edip etmediğini döndürür.
   */
  isBusy() {
    return this.status !== SCENARIO_STATUS.IDLE || this.gates.isMoving();
  }

  /**
   * Kene senaryosu (t komutu):
   * 1) tick kararı yayınlanır -> 2) 1. Kapı açılır -> bekler -> kapanır. (2. Kapı ÇALIŞMAZ)
   */
  async runTickScenario() {
    if (this.isBusy()) {
      const msg = `Yeni "Kene" senaryosu reddedildi: Sistem meşgul (${this.status})`;
      this.log(`[SENARYO] ENGELLENDİ -> ${msg}`);
      return { started: false, reason: msg };
    }

    this.status = SCENARIO_STATUS.RUNNING_TICK;
    this.log('[SENARYO] >>> KENE SENARYOSU BAŞLADI (Yalnızca 1. Kapı Tuzak Yönlendirmesi) <<<');

    try {
      this.vision.emitDecision(VISION_LABELS.TICK);
      const gate1Result = await this.gates.runGateCycle(1);
      if (!gate1Result.completed) {
        return { started: true, completed: false, reason: gate1Result.rejectedReason };
      }
      this.log('[SENARYO] <<< KENE SENARYOSU TAMAMLANDI >>>');
      return { started: true, completed: true, scenario: 'tick' };
    } finally {
      this.status = SCENARIO_STATUS.IDLE;
    }
  }

  /**
   * Kene Değil senaryosu (n komutu):
   * 1) not_tick kararı yayınlanır -> 2) 1. Kapı açılır/kapanır -> 3) 2. Kapı açılır/kapanır.
   */
  async runNotTickScenario() {
    if (this.isBusy()) {
      const msg = `Yeni "Kene Değil" senaryosu reddedildi: Sistem meşgul (${this.status})`;
      this.log(`[SENARYO] ENGELLENDİ -> ${msg}`);
      return { started: false, reason: msg };
    }

    this.status = SCENARIO_STATUS.RUNNING_NOT_TICK;
    this.log('[SENARYO] >>> KENE DEĞİL SENARYOSU BAŞLADI (1. Kapı -> ardından 2. Kapı Tahliye) <<<');

    try {
      this.vision.emitDecision(VISION_LABELS.NOT_TICK);

      const gate1Result = await this.gates.runGateCycle(1);
      if (!gate1Result.completed || this.disposed) {
        return { started: true, completed: false, reason: gate1Result.rejectedReason || 'İptal edildi' };
      }

      if (this.interGateDelayMs > 0) {
        await this._wait(this.interGateDelayMs);
      }
      if (this.disposed) {
        return { started: true, completed: false, reason: 'İptal edildi' };
      }

      const gate2Result = await this.gates.runGateCycle(2);
      if (!gate2Result.completed) {
        return { started: true, completed: false, reason: gate2Result.rejectedReason };
      }

      this.log('[SENARYO] <<< KENE DEĞİL SENARYOSU TAMAMLANDI >>>');
      return { started: true, completed: true, scenario: 'not_tick' };
    } finally {
      this.status = SCENARIO_STATUS.IDLE;
    }
  }

  /**
   * Rastgele senaryo (r komutu)
   */
  async runRandomScenario() {
    const pickTick = Math.random() < 0.5;
    return pickTick ? this.runTickScenario() : this.runNotTickScenario();
  }

  /**
   * Dashboard'dan gelen manuel kapı tetikleme komutunu işler (ticktrap/gate/command).
   * Aktif senaryo veya hareket varsa kapı kontrolcüsü üzerinden reddeder.
   * @param {{ gate: 1|2, action: 'trigger' }} cmd
   */
  async handleManualCommand(cmd) {
    if (this.status !== SCENARIO_STATUS.IDLE || this.gates.isMoving()) {
      // GateController da reddedip ilgili kapı topic'ine command_rejected yayınlar
      const res = await this.gates.runGateCycle(cmd.gate);
      if (res.completed) {
        return { accepted: true };
      }
      return { accepted: false, reason: res.rejectedReason || `Sistem meşgul: ${this.status}` };
    }

    this.status = SCENARIO_STATUS.RUNNING_MANUAL_GATE;
    this.log(`[MANUEL KOMUT] ${cmd.gate}. Kapı manuel tetiklendi`);
    try {
      const res = await this.gates.runGateCycle(cmd.gate);
      return { accepted: res.completed, reason: res.rejectedReason };
    } finally {
      this.status = SCENARIO_STATUS.IDLE;
    }
  }

  _wait(ms) {
    return new Promise((resolve) => {
      const timer = setTimeout(() => {
        this.timers.delete(timer);
        resolve();
      }, ms);
      this.timers.add(timer);
    });
  }

  /**
   * Tüm zamanlayıcıları temizler.
   */
  dispose() {
    this.disposed = true;
    for (const t of this.timers) {
      clearTimeout(t);
    }
    this.timers.clear();
    this.gates.dispose();
    this.status = SCENARIO_STATUS.IDLE;
  }
}
