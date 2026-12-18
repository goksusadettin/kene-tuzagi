/**
 * @file GateCard.jsx
 * @description Kapı Kontrol Kartı (Bölüm 5.4):
 * - 1. Kapı: Tuzak / Yönlendirme
 * - 2. Kapı: Çıkış / Bypass
 * - Anlık kapı durumu, son işlem, görsel durum göstergesi, manuel test butonu ve komut gönderim durumu.
 * - Kapı hareket ederken yeni manuel komut gönderilmesi engellenir.
 */

import React from 'react';
import { DoorOpen, DoorClosed, Play, Loader2, Clock } from 'lucide-react';
import { formatGateStateLabel, formatUnixTime } from '../utils/formatters.js';

const STATE_STYLES = {
  closed: {
    badge: 'bg-slate-800 text-slate-200 border-slate-700',
    dot: 'bg-slate-400',
    ring: 'border-slate-800',
  },
  opening: {
    badge: 'bg-amber-500/20 text-amber-300 border-amber-500/40',
    dot: 'bg-amber-400 animate-ping',
    ring: 'border-amber-500/40',
  },
  open: {
    badge: 'bg-emerald-500/20 text-emerald-300 border-emerald-500/40',
    dot: 'bg-emerald-400 animate-pulse',
    ring: 'border-emerald-500/40',
  },
  closing: {
    badge: 'bg-sky-500/20 text-sky-300 border-sky-500/40',
    dot: 'bg-sky-400 animate-ping',
    ring: 'border-sky-500/40',
  },
};

export default function GateCard({
  gateId,
  title,
  subtitle,
  gateData,
  commandStatus,
  anyGateMoving,
  isDeviceLive,
  onTrigger,
}) {
  const currentState = gateData?.state || 'closed';
  const style = STATE_STYLES[currentState] || STATE_STYLES.closed;
  const isThisGateActive = currentState !== 'closed';
  const buttonDisabled = !isDeviceLive || anyGateMoving || commandStatus?.pending;

  return (
    <section
      className={`rounded-2xl border bg-slate-900/70 p-5 shadow-xl transition-colors ${style.ring}`}
    >
      <div className="flex items-start justify-between gap-2">
        <div className="flex items-center gap-2.5">
          <div
            className={`rounded-lg p-2 ${
              isThisGateActive
                ? 'bg-emerald-500/15 text-emerald-400'
                : 'bg-slate-800 text-slate-300'
            }`}
          >
            {isThisGateActive ? <DoorOpen className="h-5 w-5" /> : <DoorClosed className="h-5 w-5" />}
          </div>
          <div>
            <h2 className="text-sm font-semibold text-white">{title}</h2>
            <p className="text-xs text-slate-400">{subtitle}</p>
          </div>
        </div>

        {/* Durum Göstergesi Rozeti */}
        <div
          data-testid={`gate-${gateId}-state`}
          className={`inline-flex items-center gap-2 rounded-lg border px-2.5 py-1 text-xs font-bold ${style.badge}`}
        >
          <span className={`h-2 w-2 rounded-full ${style.dot}`} />
          <span>{isDeviceLive ? formatGateStateLabel(currentState) : 'ÇEVRİMDIŞI'}</span>
        </div>
      </div>

      {/* 4 Aşamalı Durum Makinesi Görsel Adımları */}
      <div className="mt-4 grid grid-cols-4 gap-1.5 text-center text-[10px] font-semibold">
        {[
          { key: 'opening', label: 'Açılıyor' },
          { key: 'open', label: 'Açık' },
          { key: 'closing', label: 'Kapanıyor' },
          { key: 'closed', label: 'Kapalı' },
        ].map((step) => {
          const active = isDeviceLive && currentState === step.key;
          return (
            <div
              key={step.key}
              className={`rounded-lg border py-1.5 transition ${
                active
                  ? 'border-emerald-500/50 bg-emerald-500/15 text-emerald-300'
                  : 'border-slate-800 bg-slate-950/50 text-slate-500'
              }`}
            >
              {step.label}
            </div>
          );
        })}
      </div>

      {/* Son İşlem Bilgisi */}
      <div className="mt-4 rounded-xl border border-slate-800 bg-slate-950/60 px-3.5 py-2.5 text-xs">
        <div className="flex items-center justify-between text-slate-400">
          <span>Son İşlem:</span>
          <span className="flex items-center gap-1 font-mono text-[11px]">
            <Clock className="h-3 w-3" />
            {isDeviceLive && gateData?.ts ? formatUnixTime(gateData.ts) : '—'}
          </span>
        </div>
        <p className="mt-1 font-medium text-slate-200">
          {isDeviceLive ? gateData?.message || 'Hazır' : 'Cihaz çevrimdışı – güncel durum yok'}
        </p>
      </div>

      {/* Manuel Test Butonu ve Komut Gönderim Durumu */}
      <div className="mt-4 flex flex-col gap-2">
        <button
          type="button"
          data-testid={`gate-${gateId}-trigger`}
          disabled={buttonDisabled}
          onClick={() => onTrigger(gateId)}
          className="inline-flex w-full items-center justify-center gap-2 rounded-xl border border-emerald-500/40 bg-emerald-500/15 px-4 py-2.5 text-xs font-semibold text-emerald-200 transition hover:bg-emerald-500/25 disabled:cursor-not-allowed disabled:border-slate-800 disabled:bg-slate-800/60 disabled:text-slate-500 cursor-pointer"
        >
          {commandStatus?.pending || anyGateMoving ? (
            <Loader2 className="h-4 w-4 animate-spin" />
          ) : (
            <Play className="h-4 w-4" />
          )}
          <span>
            {!isDeviceLive
              ? 'Sistem Çevrimdışı'
              : anyGateMoving
              ? 'Kapı Hareket Halinde (Kilitli)'
              : `${gateId}. Kapı Manuel Test Tetikle`}
          </span>
        </button>

        {commandStatus?.statusText && (
          <p
            className={`text-[11px] ${
              commandStatus.isError ? 'text-rose-400' : 'text-slate-400'
            }`}
          >
            {commandStatus.statusText}
          </p>
        )}
      </div>
    </section>
  );
}
