/**
 * @file formatters.js
 * @description Dashboard üzerinde sıcaklık, güven yüzdesi, Unix zaman damgası,
 * RSSI sinyal kalitesi ve kapı durumlarını kullanıcı dostu biçime dönüştüren yardımcılar.
 */

export function formatUnixTime(unixSeconds) {
  if (!unixSeconds || !Number.isFinite(unixSeconds)) return '—';
  const d = new Date(unixSeconds * 1000);
  return d.toLocaleTimeString('tr-TR', {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
  });
}

export function formatConfidencePercent(confidence) {
  if (typeof confidence !== 'number' || !Number.isFinite(confidence)) return '—';
  const clamped = Math.min(1, Math.max(0, confidence));
  return `%${(clamped * 100).toFixed(1)}`;
}

export function formatTemperature(tempC) {
  if (tempC === null || tempC === undefined || !Number.isFinite(tempC)) return '—';
  return `${tempC.toFixed(1)} °C`;
}

export function formatRssiQuality(rssi) {
  if (typeof rssi !== 'number' || !Number.isFinite(rssi) || rssi <= -99) {
    return { label: 'Yok', color: 'text-slate-500' };
  }
  if (rssi >= -60) return { label: 'Mükemmel', color: 'text-emerald-400' };
  if (rssi >= -72) return { label: 'İyi', color: 'text-sky-400' };
  if (rssi >= -82) return { label: 'Orta', color: 'text-amber-400' };
  return { label: 'Zayıf', color: 'text-rose-400' };
}

export function formatGateStateLabel(state) {
  switch (state) {
    case 'opening':
      return 'AÇILIYOR';
    case 'open':
      return 'AÇIK';
    case 'closing':
      return 'KAPANIYOR';
    case 'closed':
      return 'KAPALI';
    default:
      return 'BİLİNMİYOR';
  }
}
