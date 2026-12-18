/**
 * @file mqtt.integration.test.js
 * @description Gerçek Mosquitto MQTT Broker üzerinde uçtan uca entegrasyon testi.
 * Geçici portlarda (TCP 11883, WS 19001) gerçek Mosquitto sürecini başlatır,
 * Simulator uygulamasını bağlar, WebSocket üzerinden (Dashboard gibi) abone olur ve:
 *   1) Bağlantı ve sistem durumunu
 *   2) Sıcaklık telemetrisini
 *   3) Kene senaryosunu (yalnızca 1. kapı)
 *   4) Kene değil senaryosunu (1. kapı -> 2. kapı)
 *   5) Bozuk JSON dayanıklılığını
 *   6) Cihaz/Simülatör bağlantı kopuşunda çevrimdışı durum bildirimini doğrular.
 */

import test from 'node:test';
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import mqtt from 'mqtt';

import { createSimulatorApp } from '../src/index.js';
import { TOPICS } from '../src/topics.js';

function findMosquittoBinary() {
  const candidates = [
    process.env.MOSQUITTO_BIN,
    'C:\\Program Files\\mosquitto\\mosquitto.exe',
    'C:\\Program Files (x86)\\mosquitto\\mosquitto.exe',
    '/usr/sbin/mosquitto',
    '/usr/bin/mosquitto',
  ].filter(Boolean);

  for (const c of candidates) {
    if (fs.existsSync(c)) return c;
  }
  return null;
}

const MOSQUITTO_BIN = findMosquittoBinary();

test(
  'Uçtan Uca Canlı Mosquitto Broker (TCP + WebSocket) Entegrasyon Testi',
  { skip: !MOSQUITTO_BIN ? 'Mosquitto ikili dosyası bulunamadı' : false, timeout: 20000 },
  async () => {
    const tcpPort = 18830 + Math.floor(Math.random() * 500);
    const wsPort = tcpPort + 1;

    const tmpConf = path.join(os.tmpdir(), `ticktrap-mosq-test-${tcpPort}.conf`);
    fs.writeFileSync(
      tmpConf,
      [
        'persistence false',
        `listener ${tcpPort} 127.0.0.1`,
        'protocol mqtt',
        'allow_anonymous true',
        `listener ${wsPort} 127.0.0.1`,
        'protocol websockets',
        'allow_anonymous true',
      ].join('\n'),
      'utf8'
    );

    const brokerProc = spawn(MOSQUITTO_BIN, ['-c', tmpConf], {
      stdio: 'ignore',
      windowsHide: true,
    });
    brokerProc.unref();

    // Broker dinlemeye başlayana kadar kısa bekleme
    await new Promise((r) => setTimeout(r, 800));

    const received = [];
    // Dashboard'un bağlandığı gibi WebSocket üzerinden bağlan!
    const dashboardSubscriber = mqtt.connect(`ws://127.0.0.1:${wsPort}`, {
      reconnectPeriod: 0,
    });

    await new Promise((resolve, reject) => {
      dashboardSubscriber.once('connect', resolve);
      dashboardSubscriber.once('error', reject);
    });

    await new Promise((resolve, reject) => {
      dashboardSubscriber.subscribe('ticktrap/#', { qos: 1 }, (err) =>
        err ? reject(err) : resolve()
      );
    });

    dashboardSubscriber.on('message', (topic, buf) => {
      try {
        received.push({ topic, payload: JSON.parse(buf.toString('utf8')) });
      } catch {
        received.push({ topic, raw: buf.toString('utf8') });
      }
    });

    const sim = createSimulatorApp({
      brokerUrl: `mqtt://127.0.0.1:${tcpPort}`,
      tempIntervalMs: 250,
      openingMs: 30,
      holdOpenMs: 40,
      closingMs: 30,
      interGateDelayMs: 25,
      logger: () => {},
    });

    try {
      await new Promise((resolve) => {
        sim.mqttClient.once('ready', resolve);
        sim.mqttClient.connect();
      });

      // Telemetri gelmesini bekle
      await new Promise((r) => setTimeout(r, 350));

      assert.ok(
        received.some((m) => m.topic === TOPICS.SYSTEM_STATUS && m.payload?.online === true),
        'Dashboard çevrimiçi sistem durumunu almalı'
      );
      assert.ok(
        received.some((m) => m.topic === TOPICS.TELEMETRY_TEMP && typeof m.payload?.temp_c === 'number'),
        'Dashboard sıcaklık telemetrisini almalı'
      );

      // Bozuk JSON gönderildiğinde simülatör çökmemeli
      dashboardSubscriber.publish(TOPICS.GATE_COMMAND, '{bozuk_json_testi');
      await new Promise((r) => setTimeout(r, 80));
      assert.equal(sim.mqttClient.connected, true);

      // Kene senaryosu testi
      received.length = 0;
      await sim.scenarios.runTickScenario();
      await new Promise((r) => setTimeout(r, 80));

      assert.ok(received.some((m) => m.topic === TOPICS.VISION_DECISION && m.payload?.label === 'tick'));
      assert.deepEqual(
        received.filter((m) => m.topic === TOPICS.GATE_1_STATE).map((m) => m.payload.state),
        ['opening', 'open', 'closing', 'closed']
      );
      assert.equal(received.filter((m) => m.topic === TOPICS.GATE_2_STATE).length, 0);

      // Kene değil senaryosu testi
      received.length = 0;
      await sim.scenarios.runNotTickScenario();
      await new Promise((r) => setTimeout(r, 80));

      assert.ok(received.some((m) => m.topic === TOPICS.VISION_DECISION && m.payload?.label === 'not_tick'));
      assert.deepEqual(
        received.filter((m) => m.topic === TOPICS.GATE_1_STATE).map((m) => m.payload.state),
        ['opening', 'open', 'closing', 'closed']
      );
      assert.deepEqual(
        received.filter((m) => m.topic === TOPICS.GATE_2_STATE).map((m) => m.payload.state),
        ['opening', 'open', 'closing', 'closed']
      );

      // Simülatör kapatıldığında çevrimdışı bildirimi düşmeli
      await sim.shutdown();
      await new Promise((r) => setTimeout(r, 100));
      assert.ok(
        received.some((m) => m.topic === TOPICS.SYSTEM_STATUS && m.payload?.online === false),
        'Simülatör kapandığında online: false yayınlanmalı'
      );
    } finally {
      await sim.shutdown().catch(() => {});
      await new Promise((resolve) => dashboardSubscriber.end(true, {}, resolve));
      brokerProc.kill();
      try {
        fs.unlinkSync(tmpConf);
      } catch {
        // yoksay
      }
    }
  }
);
