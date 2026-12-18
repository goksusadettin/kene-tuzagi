/**
 * @file visionSimulator.js
 * @description Kamera görüntü işleme (Edge Impulse sınıflandırma) simülatörü.
 * NOT: Bu modül gerçek görüntü işlemez; donanım gelmeden önce sistemi test etmek
 * amacıyla gerçekçi güven skorlarına sahip SİMÜLE kararlar üretir.
 */

import { TOPICS, VISION_LABELS, nowUnix } from './topics.js';

export class VisionSimulator {
  /**
   * @param {object} options
   * @param {(topic: string, payload: object, opts?: object) => boolean} options.publish
   * @param {(msg: string) => void} [options.logger=console.log]
   */
  constructor(options) {
    this.publish = options.publish;
    this.log = options.logger || ((msg) => console.log(msg));
  }

  /**
   * İstenen etiket için simüle sınıflandırma kararı üretir ve yayınlar.
   * @param {'tick'|'not_tick'} label
   * @param {number} [fixedConfidence] Testler için sabit güven skoru
   */
  emitDecision(label, fixedConfidence) {
    if (label !== VISION_LABELS.TICK && label !== VISION_LABELS.NOT_TICK) {
      throw new Error(`Geçersiz görüntü işleme etiketi: ${label}`);
    }

    // 0.82 - 0.98 aralığında gerçekçi güven skoru üret
    const rawConf =
      typeof fixedConfidence === 'number'
        ? fixedConfidence
        : 0.82 + Math.random() * 0.16;
    const confidence = Math.round(Math.min(1, Math.max(0, rawConf)) * 100) / 100;

    const payload = {
      label,
      confidence,
      simulated: true,
      ts: nowUnix(),
    };

    this.publish(TOPICS.VISION_DECISION, payload, { qos: 1 });
    const badge = label === VISION_LABELS.TICK ? 'KENE (tick)' : 'KENE DEĞİL (not_tick)';
    this.log(`[GÖRÜNTÜ SİM] Karar yayınlandı -> ${badge} | Güven: %${Math.round(confidence * 100)}`);
    return payload;
  }
}
