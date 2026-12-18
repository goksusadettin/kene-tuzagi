/**
 * @file DetectionCard.jsx
 * @description Yapay Zekâ Karar Kartı (Bölüm 5.3):
 * - KENE (tick): Kırmızı rozet
 * - KENE DEĞİL (not_tick): Yeşil rozet
 * - Güven skoru (0-1 doğrulanmış -> % formatında)
 * - Son karar zamanı ve sınıflandırma açıklaması
 */

import React from 'react';
import { ScanSearch, ShieldAlert, CheckCircle2, Clock } from 'lucide-react';
import { formatConfidencePercent, formatUnixTime } from '../utils/formatters.js';

export default function DetectionCard({ decision, isMqttConnected }) {
  const hasDecision =
    decision &&
    (decision.label === 'tick' || decision.label === 'not_tick') &&
    typeof decision.confidence === 'number' &&
    decision.confidence >= 0 &&
    decision.confidence <= 1;

  const isTick = hasDecision && decision.label === 'tick';
  const confidencePctNum = hasDecision ? Math.round(decision.confidence * 100) : 0;

  return (
    <section className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5 shadow-xl">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2.5">
          <div className="rounded-lg bg-violet-500/10 p-2 text-violet-400">
            <ScanSearch className="h-5 w-5" />
          </div>
          <div>
            <h2 className="text-sm font-semibold text-white">Yapay Zekâ Sınıflandırma Kararı</h2>
            <p className="text-xs text-slate-400">Topic: ticktrap/vision/decision</p>
          </div>
        </div>

        <span className="flex items-center gap-1 text-xs text-slate-400">
          <Clock className="h-3.5 w-3.5" />
          {hasDecision ? formatUnixTime(decision.ts) : '—'}
        </span>
      </div>

      {!hasDecision ? (
        <div className="mt-5 flex flex-col items-center justify-center rounded-xl border border-dashed border-slate-800 bg-slate-950/60 py-8 text-center">
          <ScanSearch className="h-7 w-7 text-slate-500" />
          <p className="mt-2 text-sm font-medium text-slate-300">Henüz Sınıflandırma Kararı Yok</p>
          <p className="mt-1 text-xs text-slate-500">
            {isMqttConnected
              ? 'Simülatörde "t" veya "n" tuşuna basarak test kararı üretebilirsiniz.'
              : 'MQTT bağlantısı bekleniyor...'}
          </p>
        </div>
      ) : (
        <div className="mt-5 space-y-4">
          {/* KENE / KENE DEĞİL Büyük Rozet */}
          <div
            className={`flex items-center justify-between rounded-xl border p-4 ${
              isTick
                ? 'border-rose-500/50 bg-rose-950/45 text-rose-100'
                : 'border-emerald-500/50 bg-emerald-950/40 text-emerald-100'
            }`}
          >
            <div className="flex items-center gap-3">
              {isTick ? (
                <ShieldAlert className="h-8 w-8 text-rose-400" />
              ) : (
                <CheckCircle2 className="h-8 w-8 text-emerald-400" />
              )}
              <div>
                <span
                  data-testid="decision-badge"
                  className={`inline-block rounded-md px-2.5 py-0.5 text-xs font-extrabold uppercase tracking-wider ${
                    isTick
                      ? 'bg-rose-500 text-white shadow shadow-rose-500/30'
                      : 'bg-emerald-500 text-slate-950 shadow shadow-emerald-500/30'
                  }`}
                >
                  {isTick ? 'KENE' : 'KENE DEĞİL'}
                </span>
                <p className="mt-1 text-xs text-slate-300">
                  {isTick
                    ? 'Servo Farklı Canlı (Bypass) yolunu kapatır, Tuzak (1. Kapı) kanalını açar.'
                    : 'Servo Tuzak yolunu kapatır, Farklı Canlı (2. Kapı / Bypass) çıkışını açar.'}
                </p>
              </div>
            </div>

            <div className="text-right">
              <div className="font-mono text-2xl font-bold text-white">
                {formatConfidencePercent(decision.confidence)}
              </div>
              <div className="text-[11px] text-slate-400">Güven Skoru</div>
            </div>
          </div>

          {/* Güven Skoru Çubuğu */}
          <div>
            <div className="h-2 w-full overflow-hidden rounded-full bg-slate-800">
              <div
                style={{ width: `${confidencePctNum}%` }}
                className={`h-full rounded-full transition-all duration-300 ${
                  isTick ? 'bg-rose-500' : 'bg-emerald-500'
                }`}
              />
            </div>
          </div>

          {/* Alt Bilgi Satırı */}
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-800 bg-slate-950/60 px-3.5 py-2 text-xs text-slate-400">
            <span>
              Ham Etiket: <code className="font-mono text-slate-200">{decision.label}</code>
            </span>
            <span>
              Son Karar Zamanı: <strong className="text-slate-200">{formatUnixTime(decision.ts)}</strong>
            </span>
            {decision.simulated && (
              <span className="rounded border border-amber-500/30 bg-amber-500/10 px-2 py-0.5 text-[10px] font-medium text-amber-300">
                Simülasyon Kararı
              </span>
            )}
          </div>
        </div>
      )}
    </section>
  );
}
