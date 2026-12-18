/**
 * @file App.jsx
 * @description TickTrap tek sayfalık gerçek zamanlı IoT kontrol paneli ana bileşeni.
 */

import React from 'react';
import { useMqtt } from './hooks/useMqtt.js';
import Header from './components/Header.jsx';
import TemperatureCard from './components/TemperatureCard.jsx';
import CameraCard from './components/CameraCard.jsx';
import DetectionCard from './components/DetectionCard.jsx';
import GateCard from './components/GateCard.jsx';
import LiveLog from './components/LiveLog.jsx';

export default function App() {
  const {
    brokerUrl,
    mqttStatus,
    isMqttConnected,
    deviceStatus,
    isDeviceLive,
    telemetry,
    isTelemetryStale,
    decision,
    gates,
    anyGateMoving,
    commandStatus,
    logs,
    clearLogs,
    triggerGate,
    dualSourceConflict,
  } = useMqtt();

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      <Header
        mqttStatus={mqttStatus}
        isMqttConnected={isMqttConnected}
        deviceStatus={deviceStatus}
        isDeviceLive={isDeviceLive}
        telemetry={telemetry}
        isTelemetryStale={isTelemetryStale}
        brokerUrl={brokerUrl}
        dualSourceConflict={dualSourceConflict}
      />

      <main className="mx-auto max-w-7xl space-y-6 px-4 py-6 sm:px-6">
        {/* Üst Izgara: Kamera Görüntüleme + Sıcaklık & Yapay Zekâ Karar Kartları */}
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
          <div className="lg:col-span-7">
            <CameraCard defaultDeviceIp={deviceStatus.ip} />
          </div>

          <div className="space-y-6 lg:col-span-5">
            <DetectionCard decision={decision} isMqttConnected={isMqttConnected} />
            <TemperatureCard
              telemetry={telemetry}
              isDeviceLive={isDeviceLive}
              isTelemetryStale={isTelemetryStale}
            />
          </div>
        </div>

        {/* Orta Izgara: İki Ayrı Kapı Kontrol Kartı */}
        <div className="grid grid-cols-1 gap-6 md:grid-cols-2">
          <GateCard
            gateId={1}
            title="1. Kapı – Tuzak / Yönlendirme"
            subtitle="GPIO 21 SG90 (0° Bölgesi) • Topic: ticktrap/gate/1/state"
            gateData={gates[1]}
            commandStatus={commandStatus[1]}
            anyGateMoving={anyGateMoving}
            isDeviceLive={isDeviceLive}
            onTrigger={triggerGate}
          />

          <GateCard
            gateId={2}
            title="2. Kapı – Çıkış / Bypass"
            subtitle="GPIO 21 SG90 (180° Bölgesi) • Topic: ticktrap/gate/2/state"
            gateData={gates[2]}
            commandStatus={commandStatus[2]}
            anyGateMoving={anyGateMoving}
            isDeviceLive={isDeviceLive}
            onTrigger={triggerGate}
          />
        </div>

        {/* Alt Bölüm: Gerçek Zamanlı Olay Akışı */}
        <LiveLog logs={logs} onClear={clearLogs} />
      </main>

      <footer className="border-t border-slate-900 py-4 text-center text-xs text-slate-500">
        TickTrap IoT Kontrol Paneli • ESP32-S3 N16R8 + OV2640 + DS18B20 + AOD4184 + SG90 • MQTT WebSocket ({brokerUrl})
      </footer>
    </div>
  );
}
