/**
 * @file simulator.test.js
 * @description Simülatör modülleri için otomatik birim ve senaryo testleri:
 * - Sabit MQTT topic sözleşmesi (Simulator <-> Dashboard <-> Firmware tutarlılığı)
 * - JSON şema doğrulama ve geçersiz/bozuk JSON dayanıklılığı
 * - Sıcaklık aralığı (36.5-37.8°C), 45°C güvenlik kesmesi ve DS18B20 sensör hatası
 * - Kene senaryosu (yalnızca 1. kapı çalışır)
 * - Kene değil senaryosu (1. kapı kapandıktan sonra 2. kapı çalışır)
 * - Aynı anda iki senaryo reddi ve kapı hareket ederken yeni komut engelleme
 */

import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

import { TOPICS } from '../src/topics.js';
import {
  safeJsonParse,
  validateSystemStatus,
  validateTelemetryTemp,
  validateVisionDecision,
  validateGateState,
  validateGateCommand,
} from '../src/validators.js';
import { SensorSimulator } from '../src/sensorSimulator.js';
import { VisionSimulator } from '../src/visionSimulator.js';
import { GateController } from '../src/gateController.js';
import { ScenarioManager } from '../src/scenarioManager.js';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const noopLog = () => {};

test('1. Merkezi MQTT topic sözleşmesi Simulator, Dashboard ve Firmware dosyalarında birebir aynıdır', () => {
  const expectedTopics = [
    'ticktrap/system/status',
    'ticktrap/telemetry/temp',
    'ticktrap/vision/decision',
    'ticktrap/gate/1/state',
    'ticktrap/gate/2/state',
    'ticktrap/gate/command',
  ];

  assert.deepEqual(Object.values(TOPICS), expectedTopics);

  const dashboardRegistry = fs.readFileSync(
    path.resolve(__dirname, '../../dashboard/src/services/topicRegistry.js'),
    'utf8'
  );
  const firmwareConfig = fs.readFileSync(
    path.resolve(__dirname, '../../firmware/config.h'),
    'utf8'
  );

  for (const t of expectedTopics) {
    assert.ok(dashboardRegistry.includes(`'${t}'`), `Dashboard içinde ${t} eksik`);
    assert.ok(firmwareConfig.includes(`"${t}"`), `Firmware config.h içinde ${t} eksik`);
  }
});

test('2. Bozuk ve geçersiz JSON mesajları çökme yaratmadan güvenli biçimde reddedilir', () => {
  const broken = safeJsonParse('{bozuk_json:::');
  assert.equal(broken.ok, false);

  const arrayPayload = safeJsonParse('[1,2,3]');
  assert.equal(arrayPayload.ok, false);

  assert.equal(validateVisionDecision({ label: 'spider', confidence: 0.9, ts: 1700000000 }).valid, false);
  assert.equal(validateVisionDecision({ label: 'tick', confidence: 1.5, ts: 1700000000 }).valid, false);
  assert.equal(validateGateState({ state: 'half_open', message: 'test', ts: 1700000000 }).valid, false);
  assert.equal(validateGateCommand({ gate: 3, action: 'trigger' }).valid, false);
  assert.equal(
    validateTelemetryTemp({ temp_c: 46.0, heater_on: true, safety_cutoff: true, ts: 1700000000 }).valid,
    false
  );
  assert.equal(
    validateSystemStatus({ online: true, ip: '192.168.1.50', rssi: -62 }).valid,
    true
  );
});

test('3. Sıcaklık simülasyonu normal aralıkta çalışır, 45°C aşımı ve sensör hatasında ısıtıcıyı kapatır', () => {
  const published = [];
  const sensor = new SensorSimulator({
    publish: (topic, payload) => {
      published.push({ topic, payload });
      return true;
    },
    logger: noopLog,
  });

  // Normal çalışma adımları (36.5°C - 37.8°C)
  for (let i = 0; i < 15; i++) {
    const p = sensor.step();
    assert.ok(p.temp_c >= 36.5 && p.temp_c <= 37.8, `Sıcaklık aralık dışı: ${p.temp_c}`);
    assert.equal(p.safety_cutoff, false);
    assert.equal(validateTelemetryTemp(p).valid, true);
  }

  // 45°C üzeri güvenlik kesmesi
  const overheatPayload = sensor.toggleOverheatSimulation();
  assert.ok(overheatPayload.temp_c > 45.0);
  assert.equal(overheatPayload.heater_on, false);
  assert.equal(overheatPayload.safety_cutoff, true);

  // Sensör hatası: ısıtıcı kesin kapalı
  const errPayload = sensor.toggleSensorErrorSimulation();
  assert.equal(errPayload.temp_c, null);
  assert.equal(errPayload.heater_on, false);
  assert.equal(errPayload.safety_cutoff, true);
  assert.equal(errPayload.sensor_error, true);

  sensor.stop();
});

test('4. Kene senaryosu (t) yalnızca 1. kapıyı çalıştırır, 2. kapı kapalı kalır', async () => {
  const events = [];
  const publish = (topic, payload) => {
    events.push({ topic, ...payload });
    return true;
  };

  const vision = new VisionSimulator({ publish, logger: noopLog });
  const gates = new GateController({
    publish,
    openingMs: 15,
    holdOpenMs: 20,
    closingMs: 15,
    logger: noopLog,
  });
  const manager = new ScenarioManager({
    vision,
    gates,
    interGateDelayMs: 10,
    logger: noopLog,
  });

  const res = await manager.runTickScenario();
  assert.equal(res.completed, true);

  assert.equal(events[0].topic, TOPICS.VISION_DECISION);
  assert.equal(events[0].label, 'tick');

  const gate1States = events.filter((e) => e.topic === TOPICS.GATE_1_STATE).map((e) => e.state);
  const gate2States = events.filter((e) => e.topic === TOPICS.GATE_2_STATE);

  assert.deepEqual(gate1States, ['opening', 'open', 'closing', 'closed']);
  assert.equal(gate2States.length, 0, 'Kene senaryosunda 2. kapı kesinlikle çalışmamalıdır');

  manager.dispose();
});

test('5. Kene değil senaryosu (n) önce 1. kapıyı tamamlar, ardından 2. kapıyı çalıştırır', async () => {
  const events = [];
  const publish = (topic, payload) => {
    events.push({ topic, ...payload });
    return true;
  };

  const vision = new VisionSimulator({ publish, logger: noopLog });
  const gates = new GateController({
    publish,
    openingMs: 15,
    holdOpenMs: 20,
    closingMs: 15,
    logger: noopLog,
  });
  const manager = new ScenarioManager({
    vision,
    gates,
    interGateDelayMs: 10,
    logger: noopLog,
  });

  const res = await manager.runNotTickScenario();
  assert.equal(res.completed, true);

  const orderedSequence = events.map((e) =>
    e.topic === TOPICS.VISION_DECISION ? `vision:${e.label}` : `${e.topic.split('/')[2]}:${e.state}`
  );

  assert.deepEqual(orderedSequence, [
    'vision:not_tick',
    '1:opening',
    '1:open',
    '1:closing',
    '1:closed',
    '2:opening',
    '2:open',
    '2:closing',
    '2:closed',
  ]);

  manager.dispose();
});

test('6. Aynı anda iki senaryo başlatılamaz ve kapı hareket ederken yeni manuel komut reddedilir', async () => {
  const events = [];
  const publish = (topic, payload) => {
    events.push({ topic, ...payload });
    return true;
  };

  const vision = new VisionSimulator({ publish, logger: noopLog });
  const gates = new GateController({
    publish,
    openingMs: 40,
    holdOpenMs: 40,
    closingMs: 40,
    logger: noopLog,
  });
  const manager = new ScenarioManager({
    vision,
    gates,
    interGateDelayMs: 15,
    logger: noopLog,
  });

  const firstPromise = manager.runTickScenario();

  // Birinci senaryo devam ederken ikinci senaryo denemesi reddedilmeli
  const secondAttempt = await manager.runNotTickScenario();
  assert.equal(secondAttempt.started, false);

  // Kapı hareket halindeyken gönderilen manuel kapı komutu reddedilmeli
  const manualWhileMoving = await manager.handleManualCommand({ gate: 2, action: 'trigger' });
  assert.equal(manualWhileMoving.accepted, false);

  const rejectedEvents = events.filter((e) => e.event === 'command_rejected');
  assert.equal(rejectedEvents.length, 1);

  const firstResult = await firstPromise;
  assert.equal(firstResult.completed, true);

  manager.dispose();
});
