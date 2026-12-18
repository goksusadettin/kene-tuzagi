/**
 * @file LiveLog.jsx
 * @description Gerçek Zamanlı Olay Akışı (Bölüm 5.5):
 * - En yeni olay en üstte
 * - Saat damgası
 * - Olay türüne göre görsel ayrım
 * - Son 200 olay bellekte tutulur
 * - Olay türüne göre filtreleme ve logları temizleme
 */

import React, { useState, useMemo } from 'react';
import {
  Activity,
  Trash2,
  Thermometer,
  ScanSearch,
  DoorOpen,
  Server,
  AlertTriangle,
} from 'lucide-react';
import { LOG_CATEGORIES, MAX_LOG_ITEMS } from '../services/eventManager.js';
import { formatUnixTime } from '../utils/formatters.js';

const FILTER_TABS = [
  { id: LOG_CATEGORIES.ALL, label: 'Tümü' },
  { id: LOG_CATEGORIES.SYSTEM, label: 'Sistem' },
  { id: LOG_CATEGORIES.TELEMETRY, label: 'Sıcaklık' },
  { id: LOG_CATEGORIES.VISION, label: 'Karar (AI)' },
  { id: LOG_CATEGORIES.GATE, label: 'Kapılar' },
  { id: LOG_CATEGORIES.ERROR, label: 'Hata / Güvenlik' },
];

const SEVERITY_BADGE = {
  info: 'border-slate-800 bg-slate-900/90 text-slate-200',
  success: 'border-emerald-500/30 bg-emerald-950/35 text-emerald-200',
  warning: 'border-amber-500/30 bg-amber-950/35 text-amber-200',
  danger: 'border-rose-500/40 bg-rose-950/45 text-rose-200',
};

function CategoryIcon({ category }) {
  switch (category) {
    case LOG_CATEGORIES.TELEMETRY:
      return <Thermometer className="h-4 w-4 shrink-0 text-amber-400" />;
    case LOG_CATEGORIES.VISION:
      return <ScanSearch className="h-4 w-4 shrink-0 text-violet-400" />;
    case LOG_CATEGORIES.GATE:
      return <DoorOpen className="h-4 w-4 shrink-0 text-sky-400" />;
    case LOG_CATEGORIES.ERROR:
      return <AlertTriangle className="h-4 w-4 shrink-0 text-rose-400" />;
    case LOG_CATEGORIES.SYSTEM:
    default:
      return <Server className="h-4 w-4 shrink-0 text-emerald-400" />;
  }
}

export default function LiveLog({ logs, onClear }) {
  const [activeFilter, setActiveFilter] = useState(LOG_CATEGORIES.ALL);

  const filteredLogs = useMemo(() => {
    if (activeFilter === LOG_CATEGORIES.ALL) return logs;
    return logs.filter((item) => item.category === activeFilter);
  }, [logs, activeFilter]);

  return (
    <section className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5 shadow-xl">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-center gap-2.5">
          <div className="rounded-lg bg-emerald-500/10 p-2 text-emerald-400">
            <Activity className="h-5 w-5" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h2 className="text-sm font-semibold text-white">Gerçek Zamanlı Olay Akışı (Live Log)</h2>
              <span className="rounded-full bg-slate-800 px-2 py-0.5 font-mono text-[11px] text-slate-300">
                {filteredLogs.length} / {MAX_LOG_ITEMS}
              </span>
            </div>
            <p className="text-xs text-slate-400">En yeni olay en üstte gösterilir</p>
          </div>
        </div>

        <button
          type="button"
          onClick={onClear}
          disabled={logs.length === 0}
          className="inline-flex items-center gap-1.5 self-start rounded-xl border border-slate-700 bg-slate-800/80 px-3 py-1.5 text-xs font-medium text-slate-300 transition hover:bg-slate-700 disabled:opacity-40 cursor-pointer"
        >
          <Trash2 className="h-3.5 w-3.5" />
          Logları Temizle
        </button>
      </div>

      {/* Kategori Filtre Sekmeleri */}
      <div className="mt-4 flex flex-wrap gap-1.5">
        {FILTER_TABS.map((tab) => {
          const isActive = activeFilter === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              onClick={() => setActiveFilter(tab.id)}
              className={`rounded-lg px-3 py-1 text-xs font-medium transition cursor-pointer ${
                isActive
                  ? 'bg-emerald-500 text-slate-950 font-semibold'
                  : 'bg-slate-950/70 text-slate-400 border border-slate-800 hover:text-slate-200'
              }`}
            >
              {tab.label}
            </button>
          );
        })}
      </div>

      {/* Olay Listesi */}
      <div className="custom-scrollbar mt-4 max-h-80 space-y-2 overflow-y-auto pr-1">
        {filteredLogs.length === 0 ? (
          <div className="rounded-xl border border-dashed border-slate-800 bg-slate-950/50 py-10 text-center text-xs text-slate-500">
            Seçili filtrede görüntülenecek olay kaydı bulunmuyor.
          </div>
        ) : (
          filteredLogs.map((entry) => (
            <div
              key={entry.id}
              className={`flex items-start justify-between gap-3 rounded-xl border px-3.5 py-2.5 text-xs ${
                SEVERITY_BADGE[entry.severity] || SEVERITY_BADGE.info
              }`}
            >
              <div className="flex items-start gap-2.5">
                <div className="mt-0.5">
                  <CategoryIcon category={entry.category} />
                </div>
                <div>
                  <p className="font-semibold">{entry.title}</p>
                  {entry.detail && <p className="mt-0.5 text-[11px] opacity-80">{entry.detail}</p>}
                </div>
              </div>
              <span className="shrink-0 font-mono text-[11px] opacity-75">
                {formatUnixTime(entry.ts)}
              </span>
            </div>
          ))
        )}
      </div>
    </section>
  );
}
