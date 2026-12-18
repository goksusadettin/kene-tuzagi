/**
 * @file dashboard.test.jsx
 * @description Dashboard doğrulayıcıları, Live Log eventManager (200 kayıt sınırı,
 * bozuk JSON dayanıklılığı) ve UI bileşenleri (45°C güvenlik alarmı, KENE/KENE DEĞİL rozetleri,
 * kapı hareket halindeyken buton kilidi, kamera bağlantı hatası placeholder'ı) için otomatik testler.
 */

import React from 'react';
import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';

import { TOPICS } from '../services/topicRegistry.js';
import {
  MAX_LOG_ITEMS,
  prependLog,
  createLogEntry,
  processMqttPacket,
} from '../services/eventManager.js';
import Header from '../components/Header.jsx';
import DetectionCard from '../components/DetectionCard.jsx';
import GateCard from '../components/GateCard.jsx';
import CameraCard from '../components/CameraCard.jsx';

describe('Dashboard MQTT Olay Yöneticisi ve Doğrulayıcılar', () => {
  it('Bozuk JSON geldiğinde çökmez ve hata logu üretir', () => {
    const res = processMqttPacket(TOPICS.TELEMETRY_TEMP, '{bozuk_json');
    expect(res.kind).toBe('invalid');
    expect(res.logs).toHaveLength(1);
    expect(res.logs[0].category).toBe('error');
  });

  it('Live Log bellekte en fazla 200 olay tutar ve en yeni olay üsttedir', () => {
    let logs = [];
    for (let i = 1; i <= 215; i++) {
      logs = prependLog(logs, createLogEntry('system', 'info', `Olay ${i}`));
    }
    expect(logs).toHaveLength(MAX_LOG_ITEMS);
    expect(logs[0].title).toBe('Olay 215');
  });

  it('Geçersiz confidence (>1) değerine sahip karar mesajını reddeder', () => {
    const bad = JSON.stringify({ label: 'tick', confidence: 1.4, ts: 1700000000 });
    const res = processMqttPacket(TOPICS.VISION_DECISION, bad);
    expect(res.kind).toBe('invalid');
  });
});

describe('Dashboard Arayüz Bileşenleri', () => {
  it('Sıcaklık 45°C üzerine çıktığında Header kırmızı güvenlik uyarısı gösterir', () => {
    render(
      <Header
        mqttStatus="connected"
        isMqttConnected={true}
        deviceStatus={{ online: true, ip: '192.168.1.50', rssi: -60 }}
        isDeviceLive={true}
        telemetry={{
          temp_c: 46.3,
          heater_on: false,
          safety_cutoff: true,
          sensor_error: false,
          ts: 1700000000,
        }}
        isTelemetryStale={false}
        brokerUrl="ws://localhost:9001"
        dualSourceConflict={false}
      />
    );

    expect(screen.getByRole('alert')).toHaveTextContent(/KRİTİK GÜVENLİK UYARISI/i);
  });

  it('Cihaz çevrimdışıyken eski IP veya sıcaklık değerlerini güncelmiş gibi göstermez', () => {
    render(
      <Header
        mqttStatus="offline"
        isMqttConnected={false}
        deviceStatus={{ online: false, ip: '192.168.1.50', rssi: -60 }}
        isDeviceLive={false}
        telemetry={{
          temp_c: 37.2,
          heater_on: true,
          safety_cutoff: false,
          sensor_error: false,
          ts: 1700000000,
        }}
        isTelemetryStale={false}
        brokerUrl="ws://localhost:9001"
        dualSourceConflict={false}
      />
    );

    expect(screen.queryByText('37.2 °C')).not.toBeInTheDocument();
    expect(screen.getByText('Bağlantı Kesildi')).toBeInTheDocument();
  });

  it('DetectionCard tick için KENE, not_tick için KENE DEĞİL rozetini ve yüzde skoru gösterir', () => {
    const { rerender } = render(
      <DetectionCard
        decision={{ label: 'tick', confidence: 0.94, ts: 1700000000 }}
        isMqttConnected={true}
      />
    );
    expect(screen.getByTestId('decision-badge')).toHaveTextContent('KENE');
    expect(screen.getByText('%94.0')).toBeInTheDocument();

    rerender(
      <DetectionCard
        decision={{ label: 'not_tick', confidence: 0.88, ts: 1700000010 }}
        isMqttConnected={true}
      />
    );
    expect(screen.getByTestId('decision-badge')).toHaveTextContent('KENE DEĞİL');
    expect(screen.getByText('%88.0')).toBeInTheDocument();
  });

  it('GateCard kapı hareket halindeyken manuel test butonunu kilitler', () => {
    const onTrigger = vi.fn();
    render(
      <GateCard
        gateId={1}
        title="1. Kapı – Tuzak / Yönlendirme"
        subtitle="Test"
        gateData={{ state: 'opening', message: '1. Kapı açılıyor', ts: 1700000000 }}
        commandStatus={{ pending: false, statusText: null, isError: false }}
        anyGateMoving={true}
        isDeviceLive={true}
        onTrigger={onTrigger}
      />
    );

    const btn = screen.getByTestId('gate-1-trigger');
    expect(btn).toBeDisabled();
    fireEvent.click(btn);
    expect(onTrigger).not.toHaveBeenCalled();
  });

  it('CameraCard başlangıçta ve stream bağlantı hatasında placeholder gösterir', () => {
    render(<CameraCard defaultDeviceIp="192.168.1.50" />);
    expect(screen.getByTestId('camera-placeholder')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /Bağlan/i }));
    const img = screen.getByAltText(/OV2640 Canlı Kamera/i);
    fireEvent.error(img);

    expect(screen.getByRole('alert')).toHaveTextContent(/Kamera akışına bağlanılamadı/i);
    expect(screen.getByTestId('camera-placeholder')).toBeInTheDocument();
  });
});
