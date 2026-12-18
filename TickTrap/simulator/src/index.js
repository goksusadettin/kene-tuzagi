/**
 * @file index.js
 * @description TickTrap Node.js MQTT Simülatörü giriş noktası ve interaktif CLI.
 * Klavye kısayolları:
 *   t -> Kene senaryosu (yalnızca 1. kapı)
 *   n -> Kene değil senaryosu (1. kapı, ardından 2. kapı)
 *   r -> Rastgele senaryo
 *   h -> 45°C üzeri güvenlik kesmesi simülasyonu (aç/kapat)
 *   e -> DS18B20 sensör hatası simülasyonu (aç/kapat)
 *   s -> Anlık sistem durumunu yazdır
 *   q -> Temiz çıkış
 */

import readline from 'node:readline';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { SimulatorMqttClient } from './mqttClient.js';
import { SensorSimulator } from './sensorSimulator.js';
import { VisionSimulator } from './visionSimulator.js';
import { GateController } from './gateController.js';
import { ScenarioManager } from './scenarioManager.js';

function timestamp() {
  return new Date().toLocaleTimeString('tr-TR', { hour12: false });
}

function log(message) {
  console.log(`[${timestamp()}] ${message}`);
}

function printBanner(brokerUrl) {
  console.log('======================================================================');
  console.log('  TickTrap - Otomatik IoT Kene Tespit ve Yakalama Sistemi (SİMÜLATÖR)');
  console.log(`  MQTT Broker : ${brokerUrl}`);
  console.log('----------------------------------------------------------------------');
  console.log('  Klavye Komutları:');
  console.log('    [t] Kene senaryosu       (tick -> yalnızca 1. Kapı)');
  console.log('    [n] Kene değil senaryosu (not_tick -> 1. Kapı, sonra 2. Kapı)');
  console.log('    [r] Rastgele senaryo');
  console.log('    [h] 45°C aşırı sıcaklık güvenlik kesmesi testi (aç/kapat)');
  console.log('    [e] DS18B20 sensör hatası testi (aç/kapat)');
  console.log('    [s] Anlık simülatör durumunu göster');
  console.log('    [q] Simülatörden güvenli çıkış');
  console.log('======================================================================');
}

export function createSimulatorApp(options = {}) {
  const mqttClient = new SimulatorMqttClient({
    brokerUrl: options.brokerUrl,
    logger: options.logger || log,
  });

  const publish = (topic, payload, opts) => mqttClient.publishValidated(topic, payload, opts);

  const sensor = new SensorSimulator({
    publish,
    intervalMs: options.tempIntervalMs ?? 3000,
    logger: options.logger || log,
  });

  const vision = new VisionSimulator({
    publish,
    logger: options.logger || log,
  });

  const gates = new GateController({
    publish,
    openingMs: options.openingMs ?? 800,
    holdOpenMs: options.holdOpenMs ?? 1600,
    closingMs: options.closingMs ?? 800,
    logger: options.logger || log,
  });

  const scenarios = new ScenarioManager({
    vision,
    gates,
    interGateDelayMs: options.interGateDelayMs ?? 350,
    logger: options.logger || log,
  });

  mqttClient.on('ready', () => {
    gates.publishInitialStates();
    sensor.start();
  });

  mqttClient.on('hardware_takeover', () => {
    sensor.stop();
  });

  mqttClient.on('hardware_released', () => {
    gates.publishInitialStates();
    sensor.start();
  });

  mqttClient.on('gate_command', (cmd) => {
    scenarios.handleManualCommand(cmd).catch((err) => {
      log(`[HATA] Manuel komut işlenemedi: ${err.message}`);
    });
  });

  let shuttingDown = false;
  async function shutdown() {
    if (shuttingDown) return;
    shuttingDown = true;
    log('[SİSTEM] Simülatör kapatılıyor, zamanlayıcılar temizleniyor...');
    sensor.stop();
    scenarios.dispose();
    await mqttClient.disconnect();
    log('[SİSTEM] Güvenli çıkış tamamlandı.');
  }

  return { mqttClient, sensor, vision, gates, scenarios, shutdown };
}

// Doğrudan CLI olarak çalıştırıldığında başlat
const isMain = Boolean(
  process.argv[1] &&
  fileURLToPath(import.meta.url).toLowerCase() === path.resolve(process.argv[1]).toLowerCase()
);

if (isMain) {
  const app = createSimulatorApp();
  printBanner(app.mqttClient.brokerUrl);
  app.mqttClient.connect();

  if (process.stdin.isTTY) {
    readline.emitKeypressEvents(process.stdin);
    process.stdin.setRawMode(true);

    process.stdin.on('keypress', async (str, key) => {
      if (!key) return;
      if (key.ctrl && key.name === 'c') {
        await app.shutdown();
        process.exit(0);
      }

      const ch = (str || key.name || '').toLowerCase();
      switch (ch) {
        case 't':
          await app.scenarios.runTickScenario();
          break;
        case 'n':
          await app.scenarios.runNotTickScenario();
          break;
        case 'r':
          await app.scenarios.runRandomScenario();
          break;
        case 'h':
          app.sensor.toggleOverheatSimulation();
          break;
        case 'e':
          app.sensor.toggleSensorErrorSimulation();
          break;
        case 's':
          log(
            `[DURUM] MQTT=${app.mqttClient.connected ? 'BAĞLI' : 'KOPUK'} | Senaryo=${app.scenarios.status} | ` +
              `Kapı1=${app.gates.getState(1)} | Kapı2=${app.gates.getState(2)} | ` +
              `Sıcaklık=${app.sensor.currentTemp.toFixed(1)}°C | Isıtıcı=${app.sensor.heaterOn ? 'AÇIK' : 'KAPALI'}`
          );
          break;
        case 'q':
          await app.shutdown();
          process.exit(0);
          break;
        default:
          break;
      }
    });
  } else {
    // Non-TTY (pipe) ortamında satır bazlı okuma desteği
    const rl = readline.createInterface({ input: process.stdin });
    rl.on('line', async (line) => {
      const ch = line.trim().toLowerCase();
      if (ch === 't') await app.scenarios.runTickScenario();
      else if (ch === 'n') await app.scenarios.runNotTickScenario();
      else if (ch === 'r') await app.scenarios.runRandomScenario();
      else if (ch === 'h') app.sensor.toggleOverheatSimulation();
      else if (ch === 'e') app.sensor.toggleSensorErrorSimulation();
      else if (ch === 'q') {
        await app.shutdown();
        process.exit(0);
      }
    });
  }

  process.on('SIGINT', async () => {
    await app.shutdown();
    process.exit(0);
  });

  process.on('SIGTERM', async () => {
    await app.shutdown();
    process.exit(0);
  });
}
