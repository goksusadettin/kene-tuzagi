/**
 * @file Header.jsx
 * @description Üst kontrol alanı (Bölüm 5.1):
 * - TickTrap sistem adı ve logosu
 * - MQTT & ESP32-S3 bağlantı durumu, IP, RSSI
 * - Üst özet: Anlık sıcaklık, ısıtıcı durumu, güvenlik kesme durumu
 * - 45°C üzeri sıcaklık veya güvenlik kesmesinde belirgin kırmızı alarm bandı
 */

import React from 'react';
import { ShieldAlert, Flame, Thermometer, AlertTriangle, Bug } from 'lucide-react';
import ConnectionStatus from './ConnectionStatus.jsx';
import { formatTemperature } from '../utils/formatters.js';

export default function Header({
  mqttStatus,
  isMqttConnected,
  deviceStatus,
  isDeviceLive,
  telemetry,
  isTelemetryStale,
  brokerUrl,
  dualSourceConflict,
}) {
  const showLiveMetrics = isDeviceLive && !isTelemetryStale && telemetry.ts !== null;
  const isOverheat =
    showLiveMetrics &&
    ((typeof telemetry.temp_c === 'number' && telemetry.temp_c > 45) ||
      (telemetry.safety_cutoff && !telemetry.sensor_error));

  return (
    <header className="border-b border-slate-800/80 bg-slate-900/75 backdrop-blur-md">
      <div className="mx-auto max-w-7xl px-4 py-4 sm:px-6">
        <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
          {/* Sol: Sistem Adı ve Logo */}
          <div className="flex items-center gap-3.5">
            <div className="flex h-11 w-11 items-center justify-center rounded-xl border border-emerald-500/30 bg-emerald-500/10 shadow-lg shadow-emerald-500/10">
              <Bug className="h-6 w-6 text-emerald-400" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h1 className="text-xl font-bold tracking-tight text-white">TickTrap</h1>
                <span className="rounded-md border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 text-[11px] font-semibold uppercase tracking-wider text-emerald-300">
                  ESP32-S3 IoT
                </span>
              </div>
              <p className="text-xs text-slate-400">
                Otomatik Kene Tespit, Termal Cezbetme ve Çift Kapılı Yakalama Sistemi
              </p>
            </div>
          </div>

          {/* Sağ: Bağlantı Durumları */}
          <ConnectionStatus
            mqttStatus={mqttStatus}
            isMqttConnected={isMqttConnected}
            deviceStatus={deviceStatus}
            isDeviceLive={isDeviceLive}
            brokerUrl={brokerUrl}
          />
        </div>

        {/* Üst Hızlı Telemetri Şeridi */}
        <div className="mt-4 grid grid-cols-1 gap-2.5 sm:grid-cols-3">
          {/* Anlık Sıcaklık */}
          <div className="flex items-center justify-between rounded-xl border border-slate-800 bg-slate-950/70 px-4 py-2.5">
            <div className="flex items-center gap-2 text-xs text-slate-400">
              <Thermometer className="h-4 w-4 text-amber-400" />
              <span>Anlık Sıcaklık</span>
            </div>
            {showLiveMetrics ? (
              <span
                className={`font-mono text-sm font-bold ${
                  isOverheat
                    ? 'text-rose-400'
                    : telemetry.sensor_error
                    ? 'text-rose-400'
                    : 'text-slate-100'
                }`}
              >
                {telemetry.sensor_error ? 'SENSÖR HATASI' : formatTemperature(telemetry.temp_c)}
              </span>
            ) : (
              <span className="text-xs font-medium text-slate-500">Bağlantı Kesildi</span>
            )}
          </div>

          {/* Isıtıcı (MOSFET) Durumu */}
          <div className="flex items-center justify-between rounded-xl border border-slate-800 bg-slate-950/70 px-4 py-2.5">
            <div className="flex items-center gap-2 text-xs text-slate-400">
              <Flame className="h-4 w-4 text-orange-400" />
              <span>MOSFET Isıtıcı</span>
            </div>
            {showLiveMetrics ? (
              <span
                className={`rounded-md px-2.5 py-0.5 text-xs font-semibold ${
                  telemetry.heater_on
                    ? 'bg-orange-500/20 text-orange-300 border border-orange-500/30'
                    : 'bg-slate-800 text-slate-300 border border-slate-700'
                }`}
              >
                {telemetry.heater_on ? 'AKTİF (ISITIYOR)' : 'KAPALI'}
              </span>
            ) : (
              <span className="text-xs font-medium text-slate-500">Bilinmiyor</span>
            )}
          </div>

          {/* Güvenlik Kesme Durumu */}
          <div className="flex items-center justify-between rounded-xl border border-slate-800 bg-slate-950/70 px-4 py-2.5">
            <div className="flex items-center gap-2 text-xs text-slate-400">
              <ShieldAlert className="h-4 w-4 text-emerald-400" />
              <span>Güvenlik Kesmesi (45°C)</span>
            </div>
            {showLiveMetrics ? (
              <span
                className={`rounded-md px-2.5 py-0.5 text-xs font-semibold ${
                  telemetry.safety_cutoff
                    ? 'bg-rose-500/25 text-rose-200 border border-rose-500/50 animate-pulse'
                    : 'bg-emerald-500/15 text-emerald-300 border border-emerald-500/30'
                }`}
              >
                {telemetry.safety_cutoff ? 'KESME AKTİF!' : 'NORMAL'}
              </span>
            ) : (
              <span className="text-xs font-medium text-slate-500">Bilinmiyor</span>
            )}
          </div>
        </div>

        {/* 45°C Üzeri Kritik Kırmızı Güvenlik Uyarısı */}
        {isOverheat && (
          <div
            role="alert"
            className="mt-3 flex items-center gap-3 rounded-xl border-2 border-rose-500 bg-rose-950/80 px-4 py-3 text-rose-100 shadow-lg shadow-rose-950/50"
          >
            <ShieldAlert className="h-6 w-6 shrink-0 text-rose-400 animate-bounce" />
            <div className="text-sm">
              <p className="font-bold text-rose-200">
                KRİTİK GÜVENLİK UYARISI: Sıcaklık 45°C Üst Sınırını Aştı ({formatTemperature(telemetry.temp_c)})!
              </p>
              <p className="text-xs text-rose-300">
                AOD4184 MOSFET çıkışı otomatik olarak kapatıldı. Sensör ve ısıtıcı devresini kontrol edin.
              </p>
            </div>
          </div>
        )}

        {/* Sensör Hatası Uyarısı */}
        {showLiveMetrics && telemetry.sensor_error && (
          <div
            role="alert"
            className="mt-3 flex items-center gap-3 rounded-xl border border-amber-500/60 bg-amber-950/60 px-4 py-2.5 text-amber-100"
          >
            <AlertTriangle className="h-5 w-5 shrink-0 text-amber-400" />
            <p className="text-xs">
              <strong className="font-semibold">DS18B20 Sensör Hatası:</strong> Geçerli sıcaklık verisi okunamıyor.
              Güvenlik gereği ısıtıcı kapalı tutulmaktadır.
            </p>
          </div>
        )}

        {/* Simülatör + Cihaz Çakışma Uyarısı */}
        {dualSourceConflict && (
          <div
            role="alert"
            className="mt-3 flex items-center gap-3 rounded-xl border border-amber-500/60 bg-amber-950/60 px-4 py-2.5 text-amber-100"
          >
            <AlertTriangle className="h-5 w-5 shrink-0 text-amber-400" />
            <p className="text-xs">
              <strong className="font-semibold">Kaynak Çakışması Algılandı:</strong> Hem gerçek ESP32-S3 hem
              simülatör aynı anda mesaj gönderiyor. Simülatör otomatik pasif moda geçmelidir.
            </p>
          </div>
        )}
      </div>
    </header>
  );
}
