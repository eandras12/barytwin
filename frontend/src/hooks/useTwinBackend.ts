import { useCallback, useEffect, useRef, useState } from 'react';
import { canScan, exportUrl, matchesMode, matchesRequest, type ScanRequest } from '../utils/acquisition';
import type {
  DigitalTwinResult,
  ExportFormat,
  HardwareCalibrationResponse,
  HardwareMode,
  HardwareModeResponse,
  HardwareStatusResponse,
  HealthResponse,
  ProfileInfo,
  SurfaceType,
  TelemetryFrame,
  WsServerMessage,
} from '../types/twin';

const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000'
).replace(/\/+$/, '');

const WS_URL =
  import.meta.env.VITE_WS_URL ||
  `${API_BASE_URL.replace(/^http/, 'ws')}/ws/telemetry`;

export type WsStatus = 'connecting' | 'connected' | 'disconnected';

export interface UseTwinBackendReturn {
  apiBaseUrl: string;
  health: HealthResponse | null;
  profiles: ProfileInfo[];
  twin: DigitalTwinResult | null;
  telemetry: TelemetryFrame | null;
  hardwareStatus: HardwareStatusResponse | null;
  hardwareMessage: string | null;
  hardwareFallbackUsed: boolean;
  isSwitchingHardware: boolean;
  isCalibratingHardware: boolean;
  wsStatus: WsStatus;
  isLoading: boolean;
  isScanning: boolean;
  error: string | null;
  startScan: (profileId: string, surface: SurfaceType, seed?: number) => Promise<void>;
  refreshLatest: () => Promise<void>;
  refreshPorts: () => Promise<void>;
  switchHardwareMode: (mode: HardwareMode, port?: string | null) => Promise<void>;
  calibrateEmptyTable: () => Promise<void>;
  getExportUrl: (fmt: ExportFormat) => string;
}

const DEFAULT_PROFILES: ProfileInfo[] = [
  { id: 'trick_cube', name: 'Trick Cube (Hidden Steel Bolt)' },
  { id: 'gaming_mouse', name: 'Gaming Mouse (Asymmetric CoM + Magnet)' },
  { id: 'l_bracket', name: 'CNC L-Bracket (Concave + Steel Dowel)' },
];

async function extractErrorDetail(res: Response, fallback: string): Promise<string> {
  try {
    const errBody = (await res.json()) as { detail?: string };
    if (typeof errBody.detail === 'string' && errBody.detail.trim()) {
      return errBody.detail;
    }
  } catch {
    // Non-JSON error body; keep fallback
  }
  return fallback;
}

export function useTwinBackend(): UseTwinBackendReturn {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [profiles, setProfiles] = useState<ProfileInfo[]>(DEFAULT_PROFILES);
  const [twin, setTwin] = useState<DigitalTwinResult | null>(null);
  const [telemetry, setTelemetry] = useState<TelemetryFrame | null>(null);
  const [hardwareStatus, setHardwareStatus] = useState<HardwareStatusResponse | null>(null);
  const [hardwareMessage, setHardwareMessage] = useState<string | null>(null);
  const [hardwareFallbackUsed, setHardwareFallbackUsed] = useState<boolean>(false);
  const [isSwitchingHardware, setIsSwitchingHardware] = useState<boolean>(false);
  const [isCalibratingHardware, setIsCalibratingHardware] = useState<boolean>(false);
  const [wsStatus, setWsStatus] = useState<WsStatus>('connecting');
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [isScanning, setIsScanning] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const wsRef = useRef<WebSocket | null>(null);
  const reconnectTimerRef = useRef<number | null>(null);
  const mountedRef = useRef<boolean>(true);
  const wsScan = useRef<ScanRequest | null>(null);
  const busy = isScanning || isCalibratingHardware || isSwitchingHardware || isLoading;

  const clearResult = useCallback(() => {
    setTwin(null);
    setTelemetry(null);
    setError(null);
    setHardwareMessage(null);
    setHardwareFallbackUsed(false);
  }, []);

  // Load the result only when its source matches the current hardware mode.
  const refreshLatest = useCallback(async (signal?: AbortSignal) => {
    setIsLoading(true);
    clearResult();
    try {
      const [healthRes, profilesRes, latestRes, portsRes] = await Promise.all([
        fetch(`${API_BASE_URL}/api/health`, { signal }),
        fetch(`${API_BASE_URL}/api/profiles`, { signal }),
        fetch(`${API_BASE_URL}/api/twin/latest`, { signal }),
        fetch(`${API_BASE_URL}/api/hardware/ports`, { signal }),
      ]);
      if (!healthRes.ok || !portsRes.ok || !profilesRes.ok) {
        throw new Error('Failed to retrieve server status and scan profiles.');
      }
      const status: HardwareStatusResponse = await portsRes.json();
      const info: HealthResponse = await healthRes.json();
      const profileList: ProfileInfo[] = await profilesRes.json();
      if (signal?.aborted || !mountedRef.current) return;
      setHealth(info);
      setHardwareStatus(status);
      setProfiles(profileList);
      if (latestRes.status === 404) return;
      if (!latestRes.ok) {
        throw new Error(await extractErrorDetail(latestRes, 'Cannot retrieve the latest scan.'));
      }
      const result: DigitalTwinResult = await latestRes.json();
      if (!matchesMode(result, status.mode)) throw new Error('Result source mismatch. Refresh status.');
      if (!signal?.aborted && mountedRef.current) setTwin(result);
    } catch (err) {
      if (!signal?.aborted && mountedRef.current) {
        setHardwareStatus(null);
        setError(err instanceof Error ? err.message : 'Backend unavailable.');
      }
    } finally {
      if (!signal?.aborted && mountedRef.current) setIsLoading(false);
    }
  }, [clearResult]);

  useEffect(() => {
    mountedRef.current = true;
    const controller = new AbortController();
    // Avoid starting two competing /latest jobs during StrictMode's setup probe.
    queueMicrotask(() => {
      if (!controller.signal.aborted) void refreshLatest(controller.signal);
    });
    return () => {
      mountedRef.current = false;
      controller.abort();
    };
  }, [refreshLatest]);

  const refreshPorts = useCallback(async () => {
    setIsSwitchingHardware(true);
    setHardwareMessage(null);
    setHardwareFallbackUsed(false);
    try {
      const res = await fetch(`${API_BASE_URL}/api/hardware/ports`);
      if (!res.ok) throw new Error(`HTTP ${res.status} fetching serial ports`);
      const data: HardwareStatusResponse = await res.json();
      if (mountedRef.current) {
        setHardwareStatus(data);
        setTwin((prev) => prev && matchesMode(prev, data.mode) ? prev : null);
      }
    } catch (err) {
      if (mountedRef.current) {
        setHardwareStatus(null);
        setTwin(null);
        setError(err instanceof Error ? err.message : 'Failed to list serial ports.');
      }
    } finally {
      if (mountedRef.current) setIsSwitchingHardware(false);
    }
  }, []);

  const switchHardwareMode = useCallback(
    async (mode: HardwareMode, port?: string | null) => {
      if (busy) return;
      clearResult();
      setIsSwitchingHardware(true);
      try {
        const res = await fetch(`${API_BASE_URL}/api/hardware/mode`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ mode, port: port ?? null }),
        });
        if (!res.ok) {
          throw new Error(await extractErrorDetail(res, `HTTP ${res.status} switching hardware mode`));
        }
        const data: HardwareModeResponse = await res.json();
        if (mountedRef.current) {
          setHardwareStatus((prev) => ({
            mode: data.mode,
            active_port: data.active_port,
            connected: data.connected,
            calibrated: false,
            available_ports: prev?.available_ports ?? [],
          }));
          setHardwareMessage(data.message);
          setHardwareFallbackUsed(Boolean(data.fallback_used));
          setHealth((prev) => (prev ? { ...prev, mode: data.mode } : prev));
        }
      } catch (err) {
        if (mountedRef.current) {
          setHardwareStatus(null);
          setError(err instanceof Error ? err.message : 'Failed to switch hardware mode.');
        }
      } finally {
        if (mountedRef.current) setIsSwitchingHardware(false);
      }
    },
    [busy, clearResult]
  );

  const calibrateEmptyTable = useCallback(async () => {
    if (busy || hardwareStatus?.mode !== 'serial' || !hardwareStatus.connected) return;
    clearResult();
    setIsCalibratingHardware(true);
    setHardwareStatus({ ...hardwareStatus, calibrated: false });
    try {
      const res = await fetch(`${API_BASE_URL}/api/hardware/calibrate`, { method: 'POST' });
      if (!res.ok) {
        throw new Error(await extractErrorDetail(res, `HTTP ${res.status} running empty-table calibration`));
      }
      const data: HardwareCalibrationResponse = await res.json();
      if (!data.calibrated) throw new Error(data.message);
      if (mountedRef.current) {
        setHardwareStatus({ ...hardwareStatus, calibrated: true });
        setHardwareMessage(data.message);
      }
    } catch (err) {
      if (mountedRef.current) {
        setError(err instanceof Error ? err.message : 'Phase 0 empty-table calibration failed.');
      }
    } finally {
      if (mountedRef.current) setIsCalibratingHardware(false);
    }
  }, [busy, clearResult, hardwareStatus]);

  const failScan = useCallback((message: string) => {
    wsScan.current = null;
    setTelemetry(null);
    setIsScanning(false);
    setError(message);
    setHardwareStatus((prev) => prev?.mode === 'serial' ? { ...prev, calibrated: false } : prev);
  }, []);

  const completeScan = useCallback((result: DigitalTwinResult, request: ScanRequest) => {
    if (!matchesRequest(result, request)) {
      failScan('Unexpected scan result. Refresh the hardware status and latest scan.');
      return;
    }
    wsScan.current = null;
    setTwin(result);
    setTelemetry(null);
    setIsScanning(false);
  }, [failScan]);

  // A broadcast from another client must not replace a local result or end a REST scan.
  useEffect(() => {
    let active = true;
    let retryDelayMs = 1500;
    function connect() {
      if (!active) return;
      setWsStatus('connecting');
      let socket: WebSocket;
      try {
        socket = new WebSocket(WS_URL);
      } catch {
        setWsStatus('disconnected');
        return;
      }
      wsRef.current = socket;
      socket.onopen = () => {
        if (!active) return;
        retryDelayMs = 1500;
        setWsStatus('connected');
      };
      socket.onmessage = (event: MessageEvent<string>) => {
        if (!active || !wsScan.current) return;
        try {
          const msg: WsServerMessage = JSON.parse(event.data);
          if (msg.type === 'telemetry') {
            if (!Number.isFinite(msg.progress)) throw new Error('Invalid progress');
            setTelemetry(msg);
          } else if (msg.type === 'scan_complete') {
            completeScan(msg.result, wsScan.current);
          } else if (msg.type === 'error') {
            failScan(msg.message);
          }
        } catch {
          failScan('Invalid scan response. Check hardware status before retrying.');
        }
      };
      socket.onclose = () => {
        if (!active) return;
        wsRef.current = null;
        setWsStatus('disconnected');
        if (wsScan.current) failScan('Connection lost. The scan may still be running.');
        reconnectTimerRef.current = window.setTimeout(() => {
          retryDelayMs = Math.min(retryDelayMs * 1.5, 10000);
          connect();
        }, retryDelayMs);
      };
    }
    queueMicrotask(connect);
    return () => {
      active = false;
      if (reconnectTimerRef.current !== null) window.clearTimeout(reconnectTimerRef.current);
      wsRef.current?.close();
      wsRef.current = null;
    };
  }, [completeScan, failScan]);

  const startScan = useCallback(
    async (profileId: string, surface: SurfaceType, seed = 42) => {
      if (busy || !hardwareStatus || !canScan(hardwareStatus)) return;
      const request: ScanRequest = {
        profile_id: profileId, surface, seed, expected_mode: hardwareStatus.mode,
      };
      clearResult();
      setIsScanning(true);
      try {
        const socket = wsRef.current;
        if (socket && socket.readyState === WebSocket.OPEN) {
          wsScan.current = request;
          socket.send(JSON.stringify({ action: 'start_scan', ...request }));
          return;
        }
        const res = await fetch(`${API_BASE_URL}/api/scan/run`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(request),
        });
        if (!res.ok) {
          throw new Error(await extractErrorDetail(res, `HTTP ${res.status} running scan`));
        }
        const result: DigitalTwinResult = await res.json();
        if (mountedRef.current) completeScan(result, request);
      } catch (err) {
        if (mountedRef.current) failScan(err instanceof Error ? err.message : 'Scan request failed.');
      }
    },
    [busy, hardwareStatus, clearResult, completeScan, failScan]
  );

  const getExportUrl = useCallback(
    (fmt: ExportFormat) => exportUrl(API_BASE_URL, fmt, twin?.scan_id ?? ''),
    [twin?.scan_id]
  );

  return {
    apiBaseUrl: API_BASE_URL,
    health,
    profiles,
    twin,
    telemetry,
    hardwareStatus,
    hardwareMessage,
    hardwareFallbackUsed,
    isSwitchingHardware,
    isCalibratingHardware,
    wsStatus,
    isLoading,
    isScanning,
    error,
    startScan,
    refreshLatest,
    refreshPorts,
    switchHardwareMode,
    calibrateEmptyTable,
    getExportUrl,
  };
}
