/**
 * @file useMqtt.js
 * @description Dashboard bileşenlerini gerçek zamanlı MQTT akışına bağlayan React hook'u.
 * - MQTT bağlantı koptuğunda veya cihaz çevrimdışı olduğunda eski verilerin güncelmiş gibi
 *   gösterilmesini engeller (isLive / isStale bayrakları).
 * - Kapı hareket halindeyken manuel komut gönderilmesini engeller.
 * - Aynı anda hem simülatör hem gerçek donanım yayın yaparsa çakışma uyarısı üretir.
 */

import { useState, useEffect, useRef, useCallback } from 'react';
import { createDashboardMqttService } from '../services/mqttClient.js';
import {
  DEFAULT_WS_BROKER_URL,
  GATE_STATES,
  MOVING_GATE_STATES,
  TELEMETRY_STALE_MS,
} from '../services/topicRegistry.js';
import {
  LOG_CATEGORIES,
  createLogEntry,
  prependLog,
  processMqttPacket,
} from '../services/eventManager.js';

const INITIAL_GATE = {
  state: GATE_STATES.CLOSED,
  message: 'Henüz veri alınmadı',
  ts: null,
  lastEvent: null,
};

export function useMqtt(brokerUrl = DEFAULT_WS_BROKER_URL) {
  const [mqttStatus, setMqttStatus] = useState('connecting'); // connecting | connected | reconnecting | offline | disconnected
  const [deviceStatus, setDeviceStatus] = useState({
    online: false,
    ip: null,
    rssi: null,
    source: null,
    ts: null,
  });
  const [telemetry, setTelemetry] = useState({
    temp_c: null,
    heater_on: false,
    safety_cutoff: false,
    sensor_error: false,
    ts: null,
    receivedAtMs: null,
  });
  const [decision, setDecision] = useState(null);
  const [gates, setGates] = useState({
    1: { ...INITIAL_GATE },
    2: { ...INITIAL_GATE },
  });
  const [commandStatus, setCommandStatus] = useState({
    1: { pending: false, statusText: null, isError: false },
    2: { pending: false, statusText: null, isError: false },
  });
  const [logs, setLogs] = useState([]);
  const [isTelemetryStale, setIsTelemetryStale] = useState(false);
  const [dualSourceConflict, setDualSourceConflict] = useState(false);

  const serviceRef = useRef(null);
  const contextRef = useRef({
    deviceOnline: false,
    safetyCutoff: false,
    recentSources: new Map(),
  });

  const appendLogs = useCallback((entries) => {
    if (!entries || entries.length === 0) return;
    setLogs((prev) => {
      let next = prev;
      for (const entry of entries) {
        next = prependLog(next, entry);
      }
      return next;
    });
  }, []);

  const clearLogs = useCallback(() => {
    setLogs([]);
  }, []);

  useEffect(() => {
    const service = createDashboardMqttService({
      brokerUrl,
      onStatusChange: (status) => {
        setMqttStatus((prevStatus) => {
          if (status === 'connected' && prevStatus !== 'connected') {
            appendLogs([
              createLogEntry(
                LOG_CATEGORIES.SYSTEM,
                'success',
                'MQTT Broker bağlantısı kuruldu',
                brokerUrl
              ),
            ]);
          } else if ((status === 'offline' || status === 'disconnected') && prevStatus === 'connected') {
            appendLogs([
              createLogEntry(
                LOG_CATEGORIES.ERROR,
                'danger',
                'MQTT bağlantı hatası: Bağlantı kesildi',
                'Otomatik yeniden bağlanma bekleniyor...'
              ),
            ]);
          }
          return status;
        });
      },
      onError: (errMessage) => {
        appendLogs([
          createLogEntry(
            LOG_CATEGORIES.ERROR,
            'danger',
            'MQTT bağlantı hatası',
            errMessage
          ),
        ]);
      },
      onMessage: (topic, rawPayload) => {
        const result = processMqttPacket(topic, rawPayload, contextRef.current);

        if (result.logs?.length) {
          appendLogs(result.logs);
        }

        // Kaynak çakışması tespiti (son 8 sn içinde hem simulator hem device görüldüyse)
        if (result.data?.source) {
          const now = Date.now();
          contextRef.current.recentSources.set(result.data.source, now);
          const devTime = contextRef.current.recentSources.get('device') || 0;
          const simTime = contextRef.current.recentSources.get('simulator') || 0;
          setDualSourceConflict(now - devTime < 8000 && now - simTime < 8000);
        }

        if (result.kind === 'system_status') {
          contextRef.current.deviceOnline = result.data.online;
          setDeviceStatus({
            online: result.data.online,
            ip: result.data.ip,
            rssi: result.data.rssi,
            source: result.data.source || null,
            ts: result.data.ts || Math.floor(Date.now() / 1000),
          });
        } else if (result.kind === 'telemetry_temp') {
          contextRef.current.safetyCutoff = Boolean(result.data.safety_cutoff);
          // Telemetri geliyorsa ancak retained status kaçırılmışsa cihazı aktif işaretle
          setDeviceStatus((prev) =>
            prev.online
              ? prev
              : {
                  ...prev,
                  online: true,
                  ip: prev.ip || (result.data.source === 'simulator' ? '127.0.0.1' : 'Bilinmiyor'),
                  source: result.data.source || prev.source,
                }
          );
          setIsTelemetryStale(false);
          setTelemetry({
            temp_c: result.data.temp_c,
            heater_on: result.data.heater_on,
            safety_cutoff: result.data.safety_cutoff,
            sensor_error: Boolean(result.data.sensor_error || result.data.temp_c === null),
            ts: result.data.ts,
            receivedAtMs: Date.now(),
          });
        } else if (result.kind === 'vision_decision') {
          setDecision({
            label: result.data.label,
            confidence: result.data.confidence,
            simulated: Boolean(result.data.simulated),
            ts: result.data.ts,
          });
        } else if (result.kind === 'gate_state') {
          const { gateId, data } = result;
          setGates((prev) => ({
            ...prev,
            [gateId]: {
              state: data.state,
              message: data.message,
              ts: data.ts,
              lastEvent: data.event || 'state_change',
            },
          }));
          setCommandStatus((prev) => ({
            ...prev,
            [gateId]: {
              pending: false,
              statusText:
                data.event === 'command_rejected'
                  ? `Reddedildi: ${data.message}`
                  : `Durum: ${data.message}`,
              isError: data.event === 'command_rejected',
            },
          }));
        }
      },
    });

    serviceRef.current = service;
    return () => {
      service.destroy();
      serviceRef.current = null;
    };
  }, [brokerUrl, appendLogs]);

  // Bayat veri (stale) zamanlayıcısı
  useEffect(() => {
    const interval = setInterval(() => {
      setTelemetry((curr) => {
        if (curr.receivedAtMs && Date.now() - curr.receivedAtMs > TELEMETRY_STALE_MS) {
          setIsTelemetryStale(true);
        }
        return curr;
      });
    }, 2000);
    return () => clearInterval(interval);
  }, []);

  const isMqttConnected = mqttStatus === 'connected';
  const isDeviceLive = isMqttConnected && deviceStatus.online;
  const anyGateMoving =
    MOVING_GATE_STATES.includes(gates[1].state) ||
    MOVING_GATE_STATES.includes(gates[2].state) ||
    gates[1].state === GATE_STATES.OPEN ||
    gates[2].state === GATE_STATES.OPEN;

  const triggerGate = useCallback(
    async (gateId) => {
      if (!isMqttConnected || !deviceStatus.online) {
        setCommandStatus((prev) => ({
          ...prev,
          [gateId]: {
            pending: false,
            statusText: 'Gönderilemedi: Sistem çevrimdışı',
            isError: true,
          },
        }));
        return false;
      }

      if (anyGateMoving) {
        setCommandStatus((prev) => ({
          ...prev,
          [gateId]: {
            pending: false,
            statusText: 'Engellendi: Kapı hareket halindeyken yeni komut gönderilemez',
            isError: true,
          },
        }));
        return false;
      }

      setCommandStatus((prev) => ({
        ...prev,
        [gateId]: { pending: true, statusText: 'Komut gönderiliyor...', isError: false },
      }));

      const res = await serviceRef.current?.sendGateCommand(gateId);
      if (!res?.sent) {
        setCommandStatus((prev) => ({
          ...prev,
          [gateId]: {
            pending: false,
            statusText: `Hata: ${res?.error || 'Komut iletilemedi'}`,
            isError: true,
          },
        }));
        return false;
      }

      setCommandStatus((prev) => ({
        ...prev,
        [gateId]: { pending: false, statusText: 'Komut iletildi, yanıt bekleniyor...', isError: false },
      }));
      return true;
    },
    [isMqttConnected, deviceStatus.online, anyGateMoving]
  );

  return {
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
  };
}
