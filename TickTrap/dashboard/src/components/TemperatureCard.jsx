/**
 * @file TemperatureCard.jsx
 * @description DS18B20 sıcaklık telemetrisi, 37.0°C hedef göstergesi,
 * MOSFET ısıtıcı durumu ve 45.0°C güvenlik kesmesi detay kartı.
 */

import React from 'react';
import { Thermometer, Flame, ShieldCheck, ShieldAlert, Clock, WifiOff } from 'lucide-react';
import { formatTemperature, formatUnixTime } from '../utils/formatters.js';

export default function TemperatureCard({ telemetry, isDeviceLive, isTelemetryStale }) {
  const hasLiveReading =
    isDeviceLive && !isTelemetryStale && telemetry.ts !== null && !telemetry.sensor_error;

  const tempVal = telemetry.temp_c;
  const isDanger = hasLiveReading && (tempVal >= 45 || telemetry.safety_cutoff);

  // 34°C - 46°C aralığını görsel ilerleme çubuğuna ölçekle
  const barPercent =
    hasLiveReading && typeof tempVal === 'number'
      ? Math.min(100, Math.max(4, ((tempVal - 34) / 12) * 100))
      : 0;

  return (
    <section className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5 shadow-xl">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2.5">
          <div className="rounded-lg bg-amber-500/10 p-2 text-amber-400">
            <Thermometer className="h-5 w-5" />
          </div>
          <div>
            <h2 className="text-sm font-semibold text-white">Termal Kontrol (DS18B20)</h2>
            <p className="text-xs text-slate-400">GPIO 1 Sensör • GPIO 2 AOD4184 MOSFET</p>
          </div>
        </div>

        <span className="flex items-center gap-1 text-xs text-slate-400">
          <Clock className="h-3.5 w-3.5" />
          {isDeviceLive && telemetry.ts ? formatUnixTime(telemetry.ts) : '—'}
        </span>
      </div>

      {/* Bağlantı yoksa eski veriyi gösterme */}
      {!isDeviceLive || isTelemetryStale ? (
        <div className="mt-5 flex flex-col items-center justify-center rounded-xl border border-dashed border-slate-800 bg-slate-950/60 py-7 text-center">
          <WifiOff className="h-7 w-7 text-slate-500" />
          <p className="mt-2 text-sm font-medium text-slate-300">
            {isTelemetryStale ? 'Telemetri Verisi Güncel Değil' : 'Cihaz Bağlantısı Yok'}
          </p>
          <p className="mt-0.5 text-xs text-slate-500">
            Canlı sıcaklık akışı bekleniyor (eski veriler gizlendi).
          </p>
        </div>
      ) : telemetry.sensor_error ? (
        <div className="mt-5 rounded-xl border border-rose-500/40 bg-rose-950/40 p-4 text-center">
          <ShieldAlert className="mx-auto h-7 w-7 text-rose-400" />
          <p className="mt-2 text-sm font-semibold text-rose-200">DS18B20 Sensör Okuma Hatası</p>
          <p className="mt-1 text-xs text-rose-300/90">
            Isıtıcı güvenlik kilidi devreye girdi (MOSFET: KAPALI).
          </p>
        </div>
      ) : (
        <>
          <div className="mt-5 flex items-baseline justify-between">
            <div>
              <span
                className={`font-mono text-4xl font-bold tracking-tight ${
                  isDanger ? 'text-rose-400' : 'text-white'
                }`}
              >
                {formatTemperature(tempVal)}
              </span>
              <p className="mt-1 text-xs text-slate-400">
                Hedef: <strong className="text-emerald-400">37.0 °C</strong> (Canlı vücut ısısı simülasyonu)
              </p>
            </div>

            <div className="text-right">
              <div
                className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs font-semibold ${
                  telemetry.heater_on
                    ? 'border-orange-500/40 bg-orange-500/15 text-orange-300'
                    : 'border-slate-700 bg-slate-800 text-slate-300'
                }`}
              >
                <Flame className="h-3.5 w-3.5" />
                {telemetry.heater_on ? 'Isıtıcı AÇIK' : 'Isıtıcı KAPALI'}
              </div>
              <div className="mt-1.5 text-[11px] text-slate-400">
                Üst Sınır: <span className="text-rose-400 font-medium">45.0 °C</span>
              </div>
            </div>
          </div>

          {/* Sıcaklık Barı */}
          <div className="mt-4">
            <div className="h-2.5 w-full overflow-hidden rounded-full bg-slate-800">
              <div
                style={{ width: `${barPercent}%` }}
                className={`h-full rounded-full transition-all duration-500 ${
                  isDanger
                    ? 'bg-rose-500'
                    : telemetry.heater_on
                    ? 'bg-gradient-to-r from-emerald-500 to-amber-400'
                    : 'bg-emerald-500'
                }`}
              />
            </div>
            <div className="mt-1.5 flex justify-between text-[11px] text-slate-500 font-mono">
              <span>34°C</span>
              <span className="text-emerald-400">37°C Hedef</span>
              <span className="text-rose-400">45°C Kesme</span>
            </div>
          </div>

          {/* Güvenlik Durum Satırı */}
          <div className="mt-4 flex items-center justify-between rounded-xl border border-slate-800/90 bg-slate-950/60 px-3.5 py-2 text-xs">
            <span className="text-slate-400">Termal Güvenlik Rölesi</span>
            {telemetry.safety_cutoff ? (
              <span className="flex items-center gap-1.5 font-semibold text-rose-400">
                <ShieldAlert className="h-4 w-4" /> KESME AKTİF
              </span>
            ) : (
              <span className="flex items-center gap-1.5 font-medium text-emerald-400">
                <ShieldCheck className="h-4 w-4" /> Güvenli Aralıkta
              </span>
            )}
          </div>
        </>
      )}
    </section>
  );
}
