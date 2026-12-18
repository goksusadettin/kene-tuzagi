/**
 * @file CameraCard.jsx
 * @description OV2640 MJPEG kamera görüntüleme bileşeni (Bölüm 5.2).
 * - Kullanıcı MJPEG stream URL girebilir (örn: http://192.168.1.50:81/stream).
 * - Bağlan / Bağlantıyı Kes butonu.
 * - Bağlantı hatasında anlaşılır hata mesajı ve profesyonel placeholder.
 * - MQTT karar akışından tamamen bağımsız çalışır.
 */

import React, { useState } from 'react';
import { Camera, CameraOff, Link2, PlugZap, Unplug, AlertCircle } from 'lucide-react';

// firmware/camera_test sketch'i kartı "ESP32-CAM-Test" adlı erişim noktası olarak açar.
export const TEST_AP_STREAM_URL = 'http://192.168.4.1:81/stream';

export default function CameraCard({ defaultDeviceIp }) {
  const suggestedUrl =
    defaultDeviceIp && defaultDeviceIp !== '127.0.0.1' && defaultDeviceIp !== 'Bilinmiyor'
      ? `http://${defaultDeviceIp}:81/stream`
      : 'http://192.168.1.50:81/stream';

  const [streamInput, setStreamInput] = useState(suggestedUrl);
  const [activeUrl, setActiveUrl] = useState('');
  const [status, setStatus] = useState('disconnected'); // disconnected | connecting | live | error
  const [errorMsg, setErrorMsg] = useState('');

  const handleConnect = (e) => {
    e.preventDefault();
    const trimmed = streamInput.trim();
    if (!trimmed) {
      setStatus('error');
      setErrorMsg('Lütfen geçerli bir MJPEG stream URL adresi girin.');
      return;
    }
    if (!/^https?:\/\//i.test(trimmed)) {
      setStatus('error');
      setErrorMsg('Stream adresi http:// veya https:// ile başlamalıdır.');
      return;
    }
    setErrorMsg('');
    setStatus('connecting');
    setActiveUrl(trimmed);
  };

  const handleDisconnect = () => {
    setActiveUrl('');
    setStatus('disconnected');
    setErrorMsg('');
  };

  const handleImgLoad = () => {
    setStatus('live');
    setErrorMsg('');
  };

  const handleImgError = () => {
    setActiveUrl('');
    setStatus('error');
    setErrorMsg(
      'Kamera akışına bağlanılamadı. ESP32-S3 kamera sunucusunun açık olduğundan ve URL adresinin doğru olduğundan emin olun.'
    );
  };

  const statusBadge = {
    disconnected: { label: 'Bağlı Değil', cls: 'bg-slate-800 text-slate-400 border-slate-700' },
    connecting: { label: 'Bağlanıyor...', cls: 'bg-amber-500/15 text-amber-300 border-amber-500/30' },
    live: { label: 'Canlı Yayın', cls: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30' },
    error: { label: 'Bağlantı Hatası', cls: 'bg-rose-500/15 text-rose-300 border-rose-500/30' },
  }[status];

  return (
    <section className="flex flex-col rounded-2xl border border-slate-800 bg-slate-900/70 p-5 shadow-xl">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2.5">
          <div className="rounded-lg bg-sky-500/10 p-2 text-sky-400">
            <Camera className="h-5 w-5" />
          </div>
          <div>
            <h2 className="text-sm font-semibold text-white">OV2640 Kamera Akışı (MJPEG)</h2>
            <p className="text-xs text-slate-400">Görüntü kanalı MQTT kararlarından bağımsızdır</p>
          </div>
        </div>

        <span className={`rounded-lg border px-2.5 py-1 text-xs font-medium ${statusBadge.cls}`}>
          {statusBadge.label}
        </span>
      </div>

      {/* Stream URL Giriş Formu */}
      <form onSubmit={handleConnect} className="mt-4 flex flex-col gap-2 sm:flex-row">
        <div className="relative flex-1">
          <Link2 className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500" />
          <input
            type="text"
            value={streamInput}
            onChange={(e) => setStreamInput(e.target.value)}
            placeholder="http://192.168.1.50:81/stream"
            aria-label="MJPEG Stream URL"
            disabled={status === 'live' || status === 'connecting'}
            className="w-full rounded-xl border border-slate-700/80 bg-slate-950 py-2 pl-9 pr-3 font-mono text-xs text-slate-100 placeholder-slate-500 focus:border-sky-500 focus:outline-none disabled:opacity-60"
          />
        </div>

        {status === 'live' || status === 'connecting' ? (
          <button
            type="button"
            onClick={handleDisconnect}
            className="inline-flex items-center justify-center gap-1.5 rounded-xl border border-rose-500/40 bg-rose-500/15 px-4 py-2 text-xs font-semibold text-rose-200 transition hover:bg-rose-500/25 cursor-pointer"
          >
            <Unplug className="h-3.5 w-3.5" />
            Bağlantıyı Kes
          </button>
        ) : (
          <button
            type="submit"
            className="inline-flex items-center justify-center gap-1.5 rounded-xl border border-sky-500/40 bg-sky-500/20 px-4 py-2 text-xs font-semibold text-sky-200 transition hover:bg-sky-500/30 cursor-pointer"
          >
            <PlugZap className="h-3.5 w-3.5" />
            Bağlan
          </button>
        )}
      </form>

      {/* Hızlı Adres Seçimi: Kamera test firmware'i (firmware/camera_test) kendi Wi-Fi ağını açar */}
      {status !== 'live' && status !== 'connecting' && (
        <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-slate-400">
          <span>Hızlı seçim:</span>
          <button
            type="button"
            onClick={() => setStreamInput(TEST_AP_STREAM_URL)}
            className="rounded-lg border border-slate-700 bg-slate-800/70 px-2.5 py-1 font-mono text-[11px] text-slate-200 transition hover:bg-slate-700 cursor-pointer"
            title="ESP32-CAM-Test Wi-Fi ağına bağlıyken kullanın"
          >
            Kamera Testi (ESP32-CAM-Test) · 192.168.4.1
          </button>
        </div>
      )}

      {/* Bağlantı Hatası Mesajı */}
      {status === 'error' && errorMsg && (
        <div
          role="alert"
          className="mt-3 flex items-start gap-2 rounded-xl border border-rose-500/40 bg-rose-950/50 px-3.5 py-2.5 text-xs text-rose-200"
        >
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
          <span>{errorMsg}</span>
        </div>
      )}

      {/* Kamera Görüntü Çerçevesi veya Profesyonel Placeholder */}
      <div className="relative mt-4 flex aspect-video w-full items-center justify-center overflow-hidden rounded-xl border border-slate-800 bg-slate-950">
        {activeUrl ? (
          <img
            src={activeUrl}
            alt="ESP32-S3 OV2640 Canlı Kamera Görüntüsü"
            onLoad={handleImgLoad}
            onError={handleImgError}
            className="h-full w-full object-contain"
          />
        ) : (
          <div
            data-testid="camera-placeholder"
            className="flex flex-col items-center justify-center px-6 text-center"
          >
            <div className="flex h-14 w-14 items-center justify-center rounded-2xl border border-slate-800 bg-slate-900/90 text-slate-500">
              <CameraOff className="h-7 w-7" />
            </div>
            <p className="mt-3 text-sm font-medium text-slate-300">
              Kamera Görüntüsü Aktif Değil
            </p>
            <p className="mt-1 max-w-sm text-xs text-slate-500">
              Donanım bağlıyken ESP32-S3 MJPEG adresini (<code className="text-slate-400">:81/stream</code>) girip{' '}
              <strong className="text-slate-400">Bağlan</strong> butonuna tıklayın. Simülasyon modunda MQTT kararları
              görüntü olmadan da çalışmaya devam eder.
            </p>
          </div>
        )}
      </div>
    </section>
  );
}
