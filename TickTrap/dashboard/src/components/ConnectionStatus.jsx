/**
 * @file ConnectionStatus.jsx
 * @description MQTT Broker, ESP32-S3 cihaz durumu, IP adresi ve Wi-Fi RSSI
 * bilgilerini gösteren kompakt bağlantı durum çubuğu. Bağlantı kesildiğinde
 * eski değerleri gizleyerek açık çevrimdışı uyarısı verir.
 */

import React from 'react';
import { Wifi, WifiOff, Server, Cpu, Radio } from 'lucide-react';
import { formatRssiQuality } from '../utils/formatters.js';

export default function ConnectionStatus({
  mqttStatus,
  isMqttConnected,
  deviceStatus,
  isDeviceLive,
  brokerUrl,
}) {
  const rssiInfo = formatRssiQuality(deviceStatus.rssi);

  const mqttBadge = isMqttConnected
    ? { text: 'MQTT Bağlı', cls: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30', dot: 'bg-emerald-400 animate-pulse' }
    : mqttStatus === 'reconnecting'
    ? { text: 'Yeniden Bağlanıyor...', cls: 'bg-amber-500/15 text-amber-300 border-amber-500/30', dot: 'bg-amber-400 animate-ping' }
    : { text: 'MQTT Bağlantısı Kesik', cls: 'bg-rose-500/15 text-rose-300 border-rose-500/30', dot: 'bg-rose-400' };

  const deviceBadge = isDeviceLive
    ? {
        text: deviceStatus.source === 'simulator' ? 'ESP32-S3 (Simülatör Aktif)' : 'ESP32-S3 Çevrimiçi',
        cls: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
      }
    : {
        text: 'ESP32-S3 Çevrimdışı',
        cls: 'bg-slate-800 text-slate-400 border-slate-700',
      };

  return (
    <div className="flex flex-wrap items-center gap-2.5 text-xs">
      {/* MQTT Broker Durumu */}
      <div
        title={`Broker: ${brokerUrl}`}
        className={`flex items-center gap-2 rounded-lg border px-3 py-1.5 font-medium ${mqttBadge.cls}`}
      >
        <span className={`h-2 w-2 rounded-full ${mqttBadge.dot}`} />
        <Server className="h-3.5 w-3.5" />
        <span>{mqttBadge.text}</span>
      </div>

      {/* ESP32-S3 Durumu */}
      <div className={`flex items-center gap-2 rounded-lg border px-3 py-1.5 font-medium ${deviceBadge.cls}`}>
        <Cpu className="h-3.5 w-3.5" />
        <span>{deviceBadge.text}</span>
      </div>

      {/* IP Adresi - Yalnızca cihaz aktifken güncel gösterilir */}
      <div className="flex items-center gap-1.5 rounded-lg border border-slate-800 bg-slate-900/90 px-3 py-1.5 text-slate-300">
        <Radio className="h-3.5 w-3.5 text-sky-400" />
        <span className="text-slate-400">IP:</span>
        <span className="font-mono font-semibold text-slate-100">
          {isDeviceLive && deviceStatus.ip ? deviceStatus.ip : 'Bağlantı Yok'}
        </span>
      </div>

      {/* Wi-Fi RSSI */}
      <div className="flex items-center gap-1.5 rounded-lg border border-slate-800 bg-slate-900/90 px-3 py-1.5 text-slate-300">
        {isDeviceLive ? (
          <Wifi className={`h-3.5 w-3.5 ${rssiInfo.color}`} />
        ) : (
          <WifiOff className="h-3.5 w-3.5 text-slate-500" />
        )}
        <span className="text-slate-400">RSSI:</span>
        {isDeviceLive && typeof deviceStatus.rssi === 'number' ? (
          <span className="font-mono font-semibold text-slate-100">
            {deviceStatus.rssi} dBm{' '}
            <span className={`font-sans text-[11px] ${rssiInfo.color}`}>({rssiInfo.label})</span>
          </span>
        ) : (
          <span className="text-slate-500">—</span>
        )}
      </div>
    </div>
  );
}
