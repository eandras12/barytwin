import { useCallback, useEffect, useRef, useState } from 'react';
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
  import.meta.env.VITE_WS_URL || 'ws://127.0.0.1:8000/ws/telemetry';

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
  const hwReqIdRef = useRef<number>(0);

  const refreshLatest = useCallback(async () => {
    try {
      const res = await fetch(`${API_BASE_URL}/api/twin/latest`);
      if (!res.ok) {
        throw new Error(`HTTP ${res.status} fetching latest twin`);
      }
      const data = (await res.json()) as DigitalTwinResult;
      if (mountedRef.current) {
        setTwin(data);
        setError(null);
      }
    } catch (err) {
      if (mountedRef.current) {
        const msg = err instanceof Error ? err.message : 'Failed to load latest twin';
        setError(msg);
      }
    }
  }, []);

  const refreshPorts = useCallback(async () => {
    const reqId = ++hwReqIdRef.current;
    try {
      const res = await fetch(`${API_BASE_URL}/api/hardware/ports`);
      if (!res.ok) {
        throw new Error(`HTTP ${res.status} fetching serial ports`);
      }
      const data = (await res.json()) as HardwareStatusResponse;
      if (mountedRef.current && reqId === hwReqIdRef.current) {
        setHardwareStatus(data);
      }
    } catch (err) {
      if (mountedRef.current && reqId === hwReqIdRef.current) {
        const msg = err instanceof Error ? err.message : 'Failed to list serial ports';
        setHardwareMessage(msg);
      }
    }
  }, []);

  const switchHardwareMode = useCallback(
    async (mode: HardwareMode, port?: string | null) => {
      const reqId = ++hwReqIdRef.current;
      setIsSwitchingHardware(true);
      try {
        const res = await fetch(`${API_BASE_URL}/api/hardware/mode`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            mode,
            port: port ?? null,
          }),
        });
        if (!res.ok) {
          throw new Error(
            await extractErrorDetail(res, `HTTP ${res.status} switching hardware mode`)
          );
        }
        const data = (await res.json()) as HardwareModeResponse;
        if (mountedRef.current && reqId === hwReqIdRef.current) {
          setHardwareStatus((prev) => ({
            mode: data.mode,
            active_port: data.active_port,
            connected: data.connected,
            calibrated: false,
            available_ports: prev?.available_ports ?? [],
          }));
          setHardwareMessage(data.message || null);
          setHardwareFallbackUsed(Boolean(data.fallback_used));
          setHealth((prev) => (prev ? { ...prev, mode: data.mode } : prev));
        }
      } catch (err) {
        if (mountedRef.current && reqId === hwReqIdRef.current) {
          const msg = err instanceof Error ? err.message : 'Failed to switch hardware mode';
          setHardwareMessage(msg);
          setHardwareFallbackUsed(true);
        }
      } finally {
        if (mountedRef.current && reqId === hwReqIdRef.current) {
          setIsSwitchingHardware(false);
        }
      }
    },
    []
  );

  const calibrateEmptyTable = useCallback(async () => {
    setIsCalibratingHardware(true);
    setHardwareFallbackUsed(false);
    try {
      const res = await fetch(`${API_BASE_URL}/api/hardware/calibrate`, {
        method: 'POST',
      });
      if (!res.ok) {
        throw new Error(
          await extractErrorDetail(res, `HTTP ${res.status} running empty-table calibration`)
        );
      }
      const data = (await res.json()) as HardwareCalibrationResponse;
      if (mountedRef.current) {
        setHardwareStatus((prev) =>
          prev ? { ...prev, calibrated: data.calibrated } : prev
        );
        setHardwareMessage(data.message);
      }
    } catch (err) {
      if (mountedRef.current) {
        setHardwareMessage(
          err instanceof Error ? err.message : 'Phase 0 empty-table calibration failed'
        );
        setHardwareFallbackUsed(true);
      }
    } finally {
      if (mountedRef.current) {
        setIsCalibratingHardware(false);
      }
    }
  }, []);

  // Initial REST bootstrap: health, profiles, latest twin, hardware ports
  useEffect(() => {
    mountedRef.current = true;
    const controller = new AbortController();

    async function bootstrap() {
      setIsLoading(true);
      try {
        const [healthRes, profilesRes, latestRes, portsRes] = await Promise.allSettled([
          fetch(`${API_BASE_URL}/api/health`, { signal: controller.signal }),
          fetch(`${API_BASE_URL}/api/profiles`, { signal: controller.signal }),
          fetch(`${API_BASE_URL}/api/twin/latest`, { signal: controller.signal }),
          fetch(`${API_BASE_URL}/api/hardware/ports`, { signal: controller.signal }),
        ]);

        if (!mountedRef.current) return;

        if (healthRes.status === 'fulfilled' && healthRes.value.ok) {
          setHealth((await healthRes.value.json()) as HealthResponse);
        }

        if (profilesRes.status === 'fulfilled' && profilesRes.value.ok) {
          const parsedProfiles = (await profilesRes.value.json()) as ProfileInfo[];
          if (Array.isArray(parsedProfiles) && parsedProfiles.length > 0) {
            setProfiles(parsedProfiles);
          }
        }

        if (portsRes.status === 'fulfilled' && portsRes.value.ok) {
          setHardwareStatus((await portsRes.value.json()) as HardwareStatusResponse);
        }

        if (latestRes.status === 'fulfilled' && latestRes.value.ok) {
          const latestTwin = (await latestRes.value.json()) as DigitalTwinResult;
          setTwin(latestTwin);
          setError(null);
        } else {
          setError(`Backend unavailable at ${API_BASE_URL}. Start FastAPI server to run live scans.`);
        }
      } catch (err) {
        if (!controller.signal.aborted && mountedRef.current) {
          setError(err instanceof Error ? err.message : 'Backend connection error');
        }
      } finally {
        if (mountedRef.current) {
          setIsLoading(false);
        }
      }
    }

    void bootstrap();

    return () => {
      mountedRef.current = false;
      controller.abort();
    };
  }, []);

  // WebSocket live telemetry connection with clean reconnect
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
        if (!active) return;
        try {
          const msg = JSON.parse(event.data) as WsServerMessage;
          if (msg.type === 'telemetry') {
            setTelemetry(msg);
          } else if (msg.type === 'scan_complete') {
            setTwin(msg.result);
            setTelemetry((prev) =>
              prev
                ? { ...prev, phase: 'complete', progress: 1.0 }
                : prev
            );
            setIsScanning(false);
            setError(null);
          } else if (msg.type === 'error') {
            setError(msg.message);
            setIsScanning(false);
          }
        } catch {
          // Ignore malformed non-JSON frames
        }
      };

      socket.onerror = () => {
        // Handled cleanly in onclose
      };

      socket.onclose = () => {
        if (!active) return;
        wsRef.current = null;
        setWsStatus('disconnected');
        setIsScanning(false);
        reconnectTimerRef.current = window.setTimeout(() => {
          retryDelayMs = Math.min(retryDelayMs * 1.5, 10000);
          connect();
        }, retryDelayMs);
      };
    }

    connect();

    return () => {
      active = false;
      if (reconnectTimerRef.current !== null) {
        window.clearTimeout(reconnectTimerRef.current);
        reconnectTimerRef.current = null;
      }
      if (wsRef.current) {
        wsRef.current.close();
        wsRef.current = null;
      }
    };
  }, []);

  const startScan = useCallback(
    async (profileId: string, surface: SurfaceType, seed = 42) => {
      setIsScanning(true);
      setError(null);

      const socket = wsRef.current;
      if (socket && socket.readyState === WebSocket.OPEN) {
        socket.send(
          JSON.stringify({
            action: 'start_scan',
            profile_id: profileId,
            surface,
            seed,
          })
        );
        return;
      }

      // Graceful REST fallback when WebSocket is disconnected
      try {
        const res = await fetch(`${API_BASE_URL}/api/scan/run`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            profile_id: profileId,
            surface,
            seed,
          }),
        });
        if (!res.ok) {
          throw new Error(await extractErrorDetail(res, `HTTP ${res.status} running scan`));
        }
        const data = (await res.json()) as DigitalTwinResult;
        if (mountedRef.current) {
          setTwin(data);
          setTelemetry({
            type: 'telemetry',
            phase: 'complete',
            progress: 1.0,
            tilt_deg: 0,
            rotation_deg: 360,
            z_mm: 0,
            load_cells_g: [
              (data.physics_com.mass_kg * 1000) / 3,
              (data.physics_com.mass_kg * 1000) / 3,
              (data.physics_com.mass_kg * 1000) / 3,
            ],
            mag_uT: [0, 0, 0],
            timestamp: Date.now() / 1000,
          });
        }
      } catch (err) {
        if (mountedRef.current) {
          setError(err instanceof Error ? err.message : 'Scan request failed');
        }
      } finally {
        if (mountedRef.current) {
          setIsScanning(false);
        }
      }
    },
    []
  );

  const getExportUrl = useCallback(
    (fmt: ExportFormat) => `${API_BASE_URL}/api/twin/export/${fmt}`,
    []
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
