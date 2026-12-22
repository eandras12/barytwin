import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import RAPIER from '@dimforge/rapier3d-compat';
import * as THREE from 'three';
import { Activity, Eye, Gauge, Pause, Play, RotateCcw, TrendingUp } from 'lucide-react';
import type { DigitalTwinResult, SurfaceType } from '../types/twin';
import {
  createIncline, downRamp, objectStartTransform, tiltQuaternion,
  RAMP_HALF_LEN, RAMP_HALF_THICK, RAMP_HALF_WIDTH, START_ALONG_RAMP, STEP_S,
} from '../utils/incline';

interface FrictionLabProps {
  twin: DigitalTwinResult;
  selectedSurface: SurfaceType;
  onSelectSurface: (surface: SurfaceType) => void;
}

interface TelemetrySample {
  t: number;
  displacementMm: number;
  tiltDeg: number;
}

// Singleton guard: RAPIER.init() must run at most once per page load (StrictMode-safe).
let rapierInitPromise: Promise<void> | null = null;
function ensureRapierInit(): Promise<void> {
  if (!rapierInitPromise) {
    rapierInitPromise = RAPIER.init().catch((err) => {
      rapierInitPromise = null;
      throw err;
    });
  }
  return rapierInitPromise;
}

const SURFACE_COLORS: Record<SurfaceType, { hex: string; label: string }> = {
  acrylic: { hex: '#1e3a5f', label: 'Acrylic' },
  fabric: { hex: '#3b2f5c', label: 'Fabric' },
  silicone: { hex: '#134e4a', label: 'Silicone' },
};

export function FrictionLab({ twin, selectedSurface, onSelectSurface }: FrictionLabProps) {
  const [tiltDeg, setTiltDeg] = useState<number>(12);
  const [isRunning, setIsRunning] = useState<boolean>(false);
  const [isAutoRamping, setIsAutoRamping] = useState<boolean>(false);
  const [rapierReady, setRapierReady] = useState<boolean>(false);
  const [rapierError, setRapierError] = useState<string | null>(null);
  const [rotated, setRotated] = useState(false);
  const [slipping, setSlipping] = useState<boolean>(false);
  const [displacementMm, setDisplacementMm] = useState<number>(0);
  const [simTimeS, setSimTimeS] = useState<number>(0);
  const [history, setHistory] = useState<TelemetrySample[]>([
    { t: 0, displacementMm: 0, tiltDeg: 12 },
  ]);

  const friction = twin.physics_com.surface_friction[selectedSurface];

  const criticalAngleDeg = useMemo(
    () => (Math.atan(friction.mu_s) * 180) / Math.PI,
    [friction.mu_s]
  );
  const exceedsCeiling = criticalAngleDeg > 40.0;

  const massKg = twin.physics_com.mass_kg;
  const dimsM = twin.geometry.dimensions_m;
  // Convert backend Z-up dimensions [dx, dy, dz] -> Three.js Y-up [dx, dz, dy]
  const boxHalfX = dimsM[0] / 2;
  const boxHalfY = dimsM[2] / 2;
  const boxHalfZ = dimsM[1] / 2;

  // Refs for physics + Three.js loop
  const canvasHostRef = useRef<HTMLDivElement | null>(null);
  const worldRef = useRef<RAPIER.World | null>(null);
  const rampBodyRef = useRef<RAPIER.RigidBody | null>(null);
  const objBodyRef = useRef<RAPIER.RigidBody | null>(null);
  const rampColliderRef = useRef<RAPIER.Collider | null>(null);
  const objColliderRef = useRef<RAPIER.Collider | null>(null);
  const rampMeshRef = useRef<THREE.Mesh | null>(null);
  const objMeshRef = useRef<THREE.Mesh | null>(null);
  const rampMatRef = useRef<THREE.MeshStandardMaterial | null>(null);

  const stateRef = useRef({
    tiltDeg: 12,
    isRunning: false,
    isAutoRamping: false,
    slipping: false,
    simTime: 0,
    rotated: false,
    lastUiUpdate: 0,
    surface: selectedSurface,
    muS: friction.mu_s,
    muK: friction.mu_k,
  });

  stateRef.current.isRunning = isRunning;
  stateRef.current.isAutoRamping = isAutoRamping;
  stateRef.current.surface = selectedSurface;
  stateRef.current.muS = friction.mu_s;
  stateRef.current.muK = friction.mu_k;

  const resetPhysicsPose = useCallback(
    (angleDeg: number) => {
      const rampBody = rampBodyRef.current;
      const objBody = objBodyRef.current;
      const rampCol = rampColliderRef.current;
      const objCol = objColliderRef.current;

      const pose = objectStartTransform(angleDeg, boxHalfY);
      stateRef.current.tiltDeg = angleDeg;
      stateRef.current.slipping = false;
      stateRef.current.simTime = 0;
      stateRef.current.rotated = false;
      setRotated(false);

      if (worldRef.current && rampBody) {
        rampBody.setTranslation({ x: 0, y: 0, z: 0 }, true);
        rampBody.setRotation(pose.q, true);
        rampBody.setNextKinematicRotation(pose.q);
      }
      if (worldRef.current && objBody) {
        objBody.setTranslation({ x: pose.x, y: pose.y, z: pose.z }, true);
        objBody.setRotation(pose.q, true);
        objBody.setLinvel({ x: 0, y: 0, z: 0 }, true);
        objBody.setAngvel({ x: 0, y: 0, z: 0 }, true);
        objBody.wakeUp();
      }
      if (worldRef.current && rampCol) rampCol.setFriction(friction.mu_s);
      if (worldRef.current && objCol) objCol.setFriction(friction.mu_s);

      if (rampMeshRef.current) {
        rampMeshRef.current.quaternion.set(pose.q.x, pose.q.y, pose.q.z, pose.q.w);
      }
      if (objMeshRef.current) {
        objMeshRef.current.position.set(pose.x, pose.y, pose.z);
        objMeshRef.current.quaternion.set(pose.q.x, pose.q.y, pose.q.z, pose.q.w);
      }

      setSlipping(false);
      setDisplacementMm(0);
      setSimTimeS(0);
      setHistory([{ t: 0, displacementMm: 0, tiltDeg: angleDeg }]);
    },
    [boxHalfY, friction.mu_s]
  );

  // Initialize Rapier WASM + Three.js scene
  useEffect(() => {
    const container = canvasHostRef.current;
    if (!container) return;

    let cancelled = false;
    let rafId = 0;
    let renderer: THREE.WebGLRenderer | null = null;
    let scene: THREE.Scene | null = null;
    let resizeObserver: ResizeObserver | null = null;

    async function setup() {
      try {
        await ensureRapierInit();
      } catch (err) {
        if (!cancelled) {
          setRapierError(
            err instanceof Error ? err.message : 'Failed to initialize Rapier.js WASM'
          );
        }
        return;
      }

      if (cancelled || !container) return;

      // Build Rapier world
      const world = new RAPIER.World({ x: 0.0, y: -9.80665, z: 0.0 });
      worldRef.current = world;

      const { rampBody, rampCollider, objBody, objCollider, initPose, comOffsetX, comOffsetY, comOffsetZ } =
        createIncline(world, stateRef.current.tiltDeg, stateRef.current.muS, massKg,
          twin.physics_com.com_m, [boxHalfX, boxHalfY, boxHalfZ]);
      rampBodyRef.current = rampBody;
      rampColliderRef.current = rampCollider;
      objBodyRef.current = objBody;
      objColliderRef.current = objCollider;

      // Build Three.js scene
      const activeScene = new THREE.Scene();
      activeScene.background = new THREE.Color('#0d0f13');
      scene = activeScene;

      const w = container.clientWidth || 500;
      const h = container.clientHeight || 260;
      const camera = new THREE.PerspectiveCamera(36, w / h, 0.01, 5);
      camera.position.set(0.03, 0.14, 0.44);
      camera.lookAt(0.01, 0.02, 0);

      renderer = new THREE.WebGLRenderer({ antialias: true });
      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
      renderer.setSize(w, h);
      container.appendChild(renderer.domElement);

      activeScene.add(new THREE.HemisphereLight('#d4d8e0', '#181b22', 0.95));
      const key = new THREE.DirectionalLight('#ffffff', 1.3);
      key.position.set(0.25, 0.5, 0.4);
      activeScene.add(key);

      // Pivot base stand
      const pivotMesh = new THREE.Mesh(
        new THREE.CylinderGeometry(0.014, 0.02, 0.03, 24),
        new THREE.MeshStandardMaterial({ color: '#272b35', metalness: 0.45, roughness: 0.45 })
      );
      pivotMesh.position.set(0, -0.024, 0);
      activeScene.add(pivotMesh);

      const floorGrid = new THREE.GridHelper(0.6, 16, '#272b35', '#181b22');
      floorGrid.position.y = -0.04;
      activeScene.add(floorGrid);

      // Ramp visual mesh
      const rampMat = new THREE.MeshStandardMaterial({
        color: SURFACE_COLORS[stateRef.current.surface].hex,
        roughness: 0.55,
        metalness: 0.2,
      });
      rampMatRef.current = rampMat;
      const rampMesh = new THREE.Mesh(
        new THREE.BoxGeometry(RAMP_HALF_LEN * 2, RAMP_HALF_THICK * 2, RAMP_HALF_WIDTH * 2),
        rampMat
      );
      rampMesh.quaternion.set(initPose.q.x, initPose.q.y, initPose.q.z, initPose.q.w);
      rampMeshRef.current = rampMesh;
      activeScene.add(rampMesh);

      // Object visual mesh
      const objMesh = new THREE.Mesh(
        new THREE.BoxGeometry(boxHalfX * 2, boxHalfY * 2, boxHalfZ * 2),
        new THREE.MeshStandardMaterial({
          color: '#38bdf8',
          roughness: 0.32,
          metalness: 0.35,
        })
      );
      objMesh.position.set(initPose.x, initPose.y, initPose.z);
      objMesh.quaternion.set(initPose.q.x, initPose.q.y, initPose.q.z, initPose.q.w);
      objMeshRef.current = objMesh;

      // CoM dot positioned at the exact same measured 3D CoM offset as Rapier mass properties
      const comDot = new THREE.Mesh(
        new THREE.SphereGeometry(0.005, 16, 16),
        new THREE.MeshBasicMaterial({ color: '#f59e0b', depthTest: false })
      );
      comDot.renderOrder = 1;
      comDot.position.set(comOffsetX, comOffsetY, comOffsetZ);
      objMesh.add(comDot);
      activeScene.add(objMesh);

      resizeObserver = new ResizeObserver((entries) => {
        for (const entry of entries) {
          const nw = entry.contentRect.width;
          const nh = entry.contentRect.height;
          if (nw > 0 && nh > 0 && renderer) {
            camera.aspect = nw / nh;
            camera.updateProjectionMatrix();
            renderer.setSize(nw, nh);
          }
        }
      });
      resizeObserver.observe(container);

      setRapierReady(true);

      let previousMs = performance.now();
      let accumulator = 0;
      const stepLoop = (nowMs: number) => {
        if (cancelled) return;
        rafId = window.requestAnimationFrame(stepLoop);

        const st = stateRef.current;
        // Fixed steps follow elapsed time on both 30 Hz and 120 Hz displays.
        // Do not simulate minutes of catch-up after returning from a background tab.
        accumulator = st.isRunning ? accumulator + Math.max(0, Math.min(0.1, (nowMs - previousMs) / 1000)) : 0;
        previousMs = nowMs;
        if (st.isRunning && worldRef.current && rampBodyRef.current && objBodyRef.current) {
          const dt = STEP_S;
          const rampRateDegPerSec = 4.0;
          while (accumulator >= dt) {
            accumulator -= dt;
            let omegaZ = 0;
            if (st.isAutoRamping && st.tiltDeg < 40) {
              const prevDeg = st.tiltDeg;
              st.tiltDeg = Math.min(40, st.tiltDeg + rampRateDegPerSec * dt);
              omegaZ = -((st.tiltDeg - prevDeg) * (Math.PI / 180)) / dt;
              const q = tiltQuaternion(st.tiltDeg);
              rampBodyRef.current.setNextKinematicRotation(q);
            }

            worldRef.current.step();
            st.simTime += dt;

            // Relative velocity wrt rotating ramp: v_rel = v_obj - (omega x r)
            const posNow = objBodyRef.current.translation();
            const vel = objBodyRef.current.linvel();
            const com = objBodyRef.current.worldCom();
            const vRampX = -omegaZ * com.y;
            const vRampY = omegaZ * com.x;
            const radSub = (st.tiltDeg * Math.PI) / 180;
            const vRelDown =
              (vel.x - vRampX) * Math.cos(radSub) - (vel.y - vRampY) * Math.sin(radSub);
            const distSub = downRamp(posNow, st.tiltDeg);
            const rotation = objBodyRef.current.rotation();
            const ramp = rampBodyRef.current.rotation();
            const alignment = Math.abs(rotation.z * ramp.z + rotation.w * ramp.w);
            // Once the box rotates by 5° relative to the ramp, its center motion
            // can no longer be interpreted as sliding displacement.
            if (alignment < Math.cos(2.5 * Math.PI / 180)) {
              st.rotated = true;
              break;
            }
            if (!st.slipping && vRelDown > 0.008 && distSub > 0.001) {
              st.slipping = true;
              rampColliderRef.current?.setFriction(st.muK);
              objColliderRef.current?.setFriction(st.muK);
            }
          }

          // Sync Three.js transforms
          const rRot = rampBodyRef.current.rotation();
          rampMesh.quaternion.set(rRot.x, rRot.y, rRot.z, rRot.w);

          const oPos = objBodyRef.current.translation();
          const oRot = objBodyRef.current.rotation();
          objMesh.position.set(oPos.x, oPos.y, oPos.z);
          objMesh.quaternion.set(oRot.x, oRot.y, oRot.z, oRot.w);

          const downDistM = downRamp(oPos, st.tiltDeg);
          const distMm = Math.max(0, downDistM * 1000);

          // Stop once object slides past ramp edge or auto-ramp finishes at 40 deg without slipping
          if (
            st.rotated || downDistM > RAMP_HALF_LEN - START_ALONG_RAMP ||
            oPos.y < -0.18 ||
            (st.isAutoRamping && st.tiltDeg >= 40 && !st.slipping && st.simTime > 10.6)
          ) {
            st.isRunning = false;
            st.isAutoRamping = false;
            setIsRunning(false);
            setIsAutoRamping(false);
          }

          if (!st.isRunning || nowMs - st.lastUiUpdate > 65) {
            setRotated(st.rotated);
            st.lastUiUpdate = nowMs;
            setTiltDeg(Number(st.tiltDeg.toFixed(1)));
            setSlipping(st.slipping);
            setDisplacementMm(Number(distMm.toFixed(1)));
            setSimTimeS(Number(st.simTime.toFixed(2)));
            setHistory((prev) => {
              const next = [
                ...prev,
                {
                  t: Number(st.simTime.toFixed(2)),
                  displacementMm: Number(distMm.toFixed(1)),
                  tiltDeg: Number(st.tiltDeg.toFixed(1)),
                },
              ];
              return next.length > 90 ? next.slice(next.length - 90) : next;
            });
          }
        }

        renderer?.render(activeScene, camera);
      };

      rafId = window.requestAnimationFrame(stepLoop);
    }

    void setup().catch((err) => {
      if (!cancelled) {
        setRapierReady(false);
        setRapierError(err instanceof Error ? err.message : 'Failed to initialize the incline simulation.');
      }
    });

    return () => {
      cancelled = true;
      window.cancelAnimationFrame(rafId);
      resizeObserver?.disconnect();
      rampBodyRef.current = null;
      objBodyRef.current = null;
      rampColliderRef.current = null;
      objColliderRef.current = null;
      if (worldRef.current) {
        const w = worldRef.current;
        worldRef.current = null;
        w.free();
      }
      rampMeshRef.current = null;
      objMeshRef.current = null;
      rampMatRef.current = null;
      if (scene) {
        scene.traverse((obj) => {
          if (obj instanceof THREE.Mesh || obj instanceof THREE.Line) {
            obj.geometry.dispose();
            if (Array.isArray(obj.material)) {
              obj.material.forEach((m) => m.dispose());
            } else {
              obj.material.dispose();
            }
          }
        });
      }
      if (renderer) {
        renderer.dispose();
        if (renderer.domElement.parentNode === container) {
          container.removeChild(renderer.domElement);
        }
      }
    };
  }, [boxHalfX, boxHalfY, boxHalfZ, massKg, twin]);

  // Update ramp color, collider friction, and reset pose cleanly when surface changes
  useEffect(() => {
    if (rampMatRef.current) {
      rampMatRef.current.color.set(SURFACE_COLORS[selectedSurface].hex);
    }
    setIsRunning(false);
    setIsAutoRamping(false);
    resetPhysicsPose(stateRef.current.tiltDeg);
  }, [selectedSurface, resetPhysicsPose]);

  const handleSliderChange = (nextAngle: number) => {
    setIsRunning(false);
    setIsAutoRamping(false);
    setTiltDeg(nextAngle);
    resetPhysicsPose(nextAngle);
  };

  const handleTogglePlay = () => {
    if (!rapierReady) return;
    if (rotated || displacementMm >= (RAMP_HALF_LEN - START_ALONG_RAMP) * 1000) {
      resetPhysicsPose(tiltDeg);
    }
    setIsAutoRamping(false);
    setIsRunning((prev) => !prev);
  };

  const handleAutoRamp = () => {
    if (!rapierReady) return;
    setTiltDeg(0);
    resetPhysicsPose(0);
    setIsAutoRamping(true);
    setIsRunning(true);
  };

  const handleReset = () => {
    setIsRunning(false);
    setIsAutoRamping(false);
    resetPhysicsPose(tiltDeg);
  };

  // Build SVG polyline path and Y-axis scale for displacement-vs-time chart
  const { chartPath, liveMaxD } = useMemo(() => {
    const maxD = Math.max(150, ...history.map((h) => h.displacementMm));
    if (history.length < 2) {
      return { chartPath: '', liveMaxD: maxD };
    }
    const maxT = Math.max(2.0, history[history.length - 1].t);
    const path = history
      .map((pt, idx) => {
        const x = 32 + (pt.t / maxT) * 260;
        const y = 94 - (pt.displacementMm / maxD) * 76;
        return `${idx === 0 ? 'M' : 'L'}${x.toFixed(1)},${y.toFixed(1)}`;
      })
      .join(' ');
    return { chartPath: path, liveMaxD: maxD };
  }, [history]);

  const criticalPct = Math.min(100, (criticalAngleDeg / 40) * 100);

  // Build Synthetic reference vs. Calibrated MuJoCo Sim2Real dual-line SVG data
  const sim2realChart = useMemo(() => {
    const s2r = twin.sim2real;
    if (!s2r?.slipped || s2r.surface !== selectedSurface) return null;
    const measured = s2r.measured_curve ?? [];
    const simulated = s2r.simulated_curve ?? [];
    const allPts = [...measured, ...simulated];
    const maxT = Math.max(
      0.5,
      ...allPts.map((p) => (Number.isFinite(p.t_s) ? p.t_s : 0))
    );
    const maxD = Math.max(
      10,
      ...allPts.map((p) => (Number.isFinite(p.displacement_mm) ? p.displacement_mm : 0))
    );

    const toXY = (t: number, d: number) => ({
      x: 42 + (Math.max(0, t) / maxT) * 500,
      y: 112 - (Math.max(0, d) / maxD) * 92,
    });

    const buildPath = (pts: typeof measured) =>
      pts.length >= 2
        ? pts
            .map((p, idx) => {
              const { x, y } = toXY(p.t_s, p.displacement_mm);
              return `${idx === 0 ? 'M' : 'L'}${x.toFixed(1)},${y.toFixed(1)}`;
            })
            .join(' ')
        : '';

    const stride = Math.max(1, Math.floor(measured.length / 22));
    const measuredDots = measured
      .filter((_, idx) => idx % stride === 0 || idx === measured.length - 1)
      .map((p) => toXY(p.t_s, p.displacement_mm));

    return {
      data: s2r,
      maxT,
      maxD,
      measuredPath: buildPath(measured),
      simulatedPath: buildPath(simulated),
      measuredDots,
    };
  }, [twin.sim2real, selectedSurface]);

  return (
    <section className="flex min-h-full flex-col divide-y divide-surface-700 bg-[#0d0f13]">
      {/* Friction Lab Toolbar */}
      <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 bg-surface-900/95 px-3 py-1.5">
        <div className="flex items-center gap-2">
          <Gauge className="h-3.5 w-3.5 stroke-[1.75] text-zinc-400" />
          <h2 className="font-mono text-[11px] font-semibold uppercase tracking-[0.08em] text-zinc-200">
            Rapier.js · Box approximation · 0°–40°
          </h2>
        </div>
        <div className="flex items-center gap-3 font-mono text-[10px] tabular-nums">
          <span
            className={`inline-flex items-center gap-1.5 font-medium ${
              rotated || slipping ? 'text-rose-300' : 'text-zinc-300'
            }`}
          >
            <span
              className={`h-1.5 w-1.5 rounded-full ${
                rotated || slipping ? 'bg-rose-400' : 'bg-zinc-400'
              }`}
            />
            {rotated ? 'ROTATION > 5° · STOPPED'
              : slipping ? 'SLIDING (μk)' : simTimeS === 0 ? 'IDLE' : 'NO SLIP DETECTED'}
          </span>
          <span className="h-3 w-px bg-surface-700" />
          <span className="text-zinc-500">
            {rapierReady ? 'RAPIER WASM READY' : rapierError ? 'SIMULATION UNAVAILABLE' : 'LOADING WASM...'}
          </span>
        </div>
      </div>

      {rapierError && (
        <div className="border-l-2 border-rose-400 bg-rose-500/10 px-3 py-2 font-mono text-xs text-rose-200">
          {rapierError}
        </div>
      )}

      {/* Upper Split: 3D Rapier Canvas + Controls & Live Telemetry Chart */}
      <div className="grid grid-cols-1 divide-y divide-surface-700 lg:grid-cols-12 lg:divide-x lg:divide-y-0">
        {/* Live 3D Incline Canvas */}
        <div className="relative h-[260px] overflow-hidden bg-[#0d0f13] lg:col-span-7 lg:h-[330px]">
          <div ref={canvasHostRef} className="h-full w-full" />
          <div className="pointer-events-none absolute left-3 top-2.5 flex flex-wrap items-center gap-x-4 gap-y-1 font-mono text-[10px] tabular-nums">
            <span className="text-zinc-200">θ = {tiltDeg.toFixed(1)}°</span>
            <span className="text-amber-300">θ_crit = {criticalAngleDeg.toFixed(1)}°</span>
            <span className="text-zinc-400">Δs = {displacementMm.toFixed(1)} mm</span>
          </div>
          {exceedsCeiling && (
            <div className="pointer-events-none absolute bottom-2.5 left-3 font-mono text-[10px] tabular-nums text-amber-300">
              arctan(μs) = {criticalAngleDeg.toFixed(1)}° &gt; 40° hardware ceiling
            </div>
          )}
        </div>

        {/* Right Controls & Live Displacement Plot */}
        <div className="flex flex-col divide-y divide-surface-700 bg-surface-900/50 lg:col-span-5">
          {/* Surface Selector */}
          <div className="grid grid-cols-3 divide-x divide-surface-700">
            {(['acrylic', 'fabric', 'silicone'] as SurfaceType[]).map((s) => {
              const active = selectedSurface === s;
              const f = twin.physics_com.surface_friction[s];
              return (
                <button
                  key={s}
                  type="button"
                  onClick={() => {
                    setIsRunning(false);
                    setIsAutoRamping(false);
                    onSelectSurface(s);
                  }}
                  className={`px-2.5 py-2 text-left transition-colors ${
                    active
                      ? 'bg-surface-800 text-zinc-100'
                      : 'bg-surface-950/40 text-zinc-500 hover:bg-surface-850 hover:text-zinc-300'
                  }`}
                >
                  <div className="flex items-center justify-between gap-1 text-[11px] font-medium">
                    <span>{SURFACE_COLORS[s].label}</span>
                    <span
                      className={`h-1.5 w-1.5 rounded-full ${
                        active ? 'bg-sky-400' : 'bg-zinc-700'
                      }`}
                    />
                  </div>
                  <div className="mt-0.5 font-mono text-[10px] tabular-nums text-zinc-400">
                    {f.mu_s.toFixed(2)} / {f.mu_k.toFixed(2)}
                  </div>
                </button>
              );
            })}
          </div>

          {/* Tilt Slider with Critical Angle Tick */}
          <div className="space-y-1.5 px-3 py-2.5">
            <div className="flex items-center justify-between font-mono text-[10px] tabular-nums">
              <label htmlFor="tilt-slider" className="uppercase tracking-wider text-zinc-500">
                Incline Angle (0° – 40°)
              </label>
              <span className="font-semibold text-zinc-100">{tiltDeg.toFixed(1)}°</span>
            </div>
            <div className="relative pt-1">
              <input
                id="tilt-slider"
                type="range"
                min={0}
                max={40}
                step={0.5}
                value={tiltDeg}
                onChange={(e) => handleSliderChange(parseFloat(e.target.value))}
                className="twin-slider w-full"
              />
              <div
                className="pointer-events-none absolute top-0 h-5 w-0.5 bg-amber-400"
                style={{ left: `${criticalPct}%` }}
                title={`Critical slip angle: ${criticalAngleDeg.toFixed(1)}°`}
              />
            </div>
            <div className="flex justify-between font-mono text-[10px] tabular-nums text-zinc-500">
              <span>0°</span>
              <span className="text-amber-300">
                θ_c = arctan({friction.mu_s.toFixed(2)}) = {criticalAngleDeg.toFixed(1)}°
              </span>
              <span>40°</span>
            </div>
          </div>

          {/* Transport Controls */}
          <div className="grid grid-cols-3 divide-x divide-surface-700">
            <button
              type="button"
              onClick={handleTogglePlay}
              disabled={!rapierReady}
              className="flex items-center justify-center gap-1.5 bg-zinc-100 px-3 py-2 font-mono text-[11px] font-semibold uppercase text-zinc-950 transition-colors hover:bg-white disabled:opacity-40"
            >
              {isRunning ? (
                <>
                  <Pause className="h-3.5 w-3.5" /> Pause
                </>
              ) : (
                <>
                  <Play className="h-3.5 w-3.5 fill-current" /> Play
                </>
              )}
            </button>
            <button
              type="button"
              onClick={handleAutoRamp}
              disabled={!rapierReady}
              className={`flex items-center justify-center gap-1.5 px-3 py-2 font-mono text-[11px] font-medium uppercase transition-colors disabled:opacity-40 ${
                isAutoRamping
                  ? 'bg-amber-500/15 text-amber-200'
                  : 'bg-surface-900 text-zinc-200 hover:bg-surface-800'
              }`}
            >
              <TrendingUp className="h-3.5 w-3.5 text-amber-400" /> 0→40°
            </button>
            <button
              type="button"
              onClick={handleReset}
              disabled={!rapierReady}
              className="flex items-center justify-center gap-1.5 bg-surface-900 px-3 py-2 font-mono text-[11px] font-medium uppercase text-zinc-300 transition-colors hover:bg-surface-800 hover:text-zinc-100 disabled:opacity-40"
            >
              <RotateCcw className="h-3.5 w-3.5" /> Reset
            </button>
          </div>

          {/* SVG Displacement vs Time Telemetry Chart */}
          <div className="flex-1 bg-[#0d0f13] px-3 py-2">
            <div className="mb-1 flex items-center justify-between font-mono text-[10px] tabular-nums text-zinc-500">
              <span>SLIDE DISPLACEMENT (mm) vs TIME (s)</span>
              <span className="text-zinc-300">t = {simTimeS.toFixed(2)}s</span>
            </div>
            <svg viewBox="0 0 300 105" className="h-24 w-full overflow-visible">
              <line x1="32" y1="18" x2="292" y2="18" stroke="#222630" strokeDasharray="2 3" />
              <line x1="32" y1="56" x2="292" y2="56" stroke="#222630" strokeDasharray="2 3" />
              <line x1="32" y1="94" x2="292" y2="94" stroke="#323846" />
              <line x1="32" y1="14" x2="32" y2="94" stroke="#323846" />
              <text x="29" y="21" textAnchor="end" fill="#71717a" fontSize="7.5" fontFamily="monospace">
                {liveMaxD.toFixed(0)}mm
              </text>
              <text x="29" y="96" textAnchor="end" fill="#71717a" fontSize="7.5" fontFamily="monospace">
                0
              </text>
              {chartPath && (
                <path
                  d={chartPath}
                  fill="none"
                  stroke={slipping ? '#ef4444' : '#38bdf8'}
                  strokeWidth="1.75"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                />
              )}
            </svg>
          </div>
        </div>
      </div>

      {/* Lower Split: OpenCV Optical Flow Table + MuJoCo Sim2Real Curve */}
      {twin.surface === selectedSurface && twin.sim2real && !twin.sim2real.slipped && (
        <div className="px-3 py-2 font-mono text-xs text-amber-300">
          No slip at {twin.sim2real.test_angle_deg.toFixed(1)}°. Kinetic friction was not fitted.
        </div>
      )}
      {twin.surface === selectedSurface && (twin.optical_flow || sim2realChart) && (
        <div className="grid grid-cols-1 divide-y divide-surface-700 xl:grid-cols-12 xl:divide-x xl:divide-y-0">
          {/* 120 fps OpenCV Optical Flow Property Table */}
          {twin.optical_flow && (
            <div
              aria-label="OpenCV Optical Flow Telemetry"
              className="flex flex-col bg-surface-900/40 xl:col-span-4"
            >
              <div className="flex items-center justify-between border-b border-surface-700 bg-surface-900/80 px-3 py-1.5 font-mono text-[10px] uppercase">
                <span className="inline-flex items-center gap-1.5 font-semibold text-zinc-300">
                  <Eye className="h-3 w-3 text-zinc-400" />
                  Synthetic video · LK {twin.optical_flow.fps} fps
                </span>
                <span
                  className={
                    twin.optical_flow.tip_over_detected
                      ? 'text-rose-300'
                      : twin.optical_flow.slip_detected
                        ? 'text-sky-300'
                        : 'text-amber-300'
                  }
                >
                  {twin.optical_flow.confidence <= 0
                    ? 'NO TRACK'
                    : twin.optical_flow.tip_over_detected
                    ? 'TIP-OVER'
                    : twin.optical_flow.slip_detected
                      ? 'SLIP DETECTED'
                      : 'NO SLIP'}
                </span>
              </div>

              <div className="divide-y divide-surface-800/80 font-mono text-[11px] tabular-nums">
                <div className="flex justify-between px-3 py-1.5">
                  <span className="text-zinc-500">μs / μk estimates</span>
                  <span className="text-zinc-100">
                    {twin.optical_flow.mu_s_cv != null
                      ? twin.optical_flow.mu_s_cv.toFixed(3)
                      : '—'}{' '}
                    /{' '}
                    {twin.optical_flow.mu_k_cv != null
                      ? twin.optical_flow.mu_k_cv.toFixed(3)
                      : '—'}
                  </span>
                </div>
                <div className="flex justify-between px-3 py-1.5">
                  <span className="text-zinc-500">Tracked Features</span>
                  <span className="text-zinc-100">{twin.optical_flow.tracked_features} pts</span>
                </div>
                <div className="flex justify-between px-3 py-1.5">
                  <span className="text-zinc-500">Peak Displacement</span>
                  <span className="text-zinc-100">
                    {twin.optical_flow.peak_displacement_mm.toFixed(1)} mm
                  </span>
                </div>
                <div className="flex justify-between px-3 py-1.5">
                  <span className="text-zinc-500">Max Rotation</span>
                  <span
                    className={
                      twin.optical_flow.tip_over_detected ? 'text-rose-300' : 'text-zinc-100'
                    }
                  >
                    {twin.optical_flow.max_rotation_deg.toFixed(1)}°
                  </span>
                </div>
                <div className="flex justify-between px-3 py-1.5">
                  <span className="text-zinc-500">Frames · Confidence</span>
                  <span className="text-zinc-300">
                    {twin.optical_flow.frame_count}f · {(twin.optical_flow.confidence * 100).toFixed(0)}%
                  </span>
                </div>
              </div>
            </div>
          )}

          {/* Synthetic reference vs. Calibrated MuJoCo Sim2Real Comparison */}
          {sim2realChart && (
            <div className="flex flex-col bg-[#0d0f13] xl:col-span-8">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-surface-700 bg-surface-900/80 px-3 py-1.5 font-mono text-[10px] tabular-nums">
                <div className="flex items-center gap-1.5">
                  <Activity className="h-3 w-3 text-emerald-400" />
                  <span className="font-semibold uppercase text-zinc-300">
                    Synthetic slide fit · MuJoCo v{sim2realChart.data.mujoco_version}
                  </span>
                </div>
                <div className="flex flex-wrap items-center gap-3 text-zinc-400">
                  <span>
                    RMSE <strong className="text-emerald-400">{sim2realChart.data.rmse_mm.toFixed(2)} mm</strong>
                  </span>
                  <span>
                    μk_cal <strong className="text-zinc-100">{sim2realChart.data.mu_k_calibrated.toFixed(3)}</strong>
                  </span>
                  <span>θ {sim2realChart.data.test_angle_deg.toFixed(1)}°</span>
                </div>
              </div>

              <div className="flex-1 p-2.5">
                <svg
                  viewBox="0 0 560 132"
                  className="h-32 w-full"
                  role="img"
                  aria-label="Synthetic reference vs MuJoCo Sim2Real slide displacement chart"
                >
                  <line x1="42" y1="20" x2="542" y2="20" stroke="#222630" strokeDasharray="3 3" />
                  <line x1="42" y1="66" x2="542" y2="66" stroke="#222630" strokeDasharray="3 3" />
                  <line x1="42" y1="112" x2="542" y2="112" stroke="#323846" />
                  <line x1="42" y1="16" x2="42" y2="112" stroke="#323846" />

                  <text x="38" y="23" textAnchor="end" fill="#71717a" fontSize="9" fontFamily="monospace">
                    {sim2realChart.maxD.toFixed(0)}mm
                  </text>
                  <text x="38" y="69" textAnchor="end" fill="#71717a" fontSize="9" fontFamily="monospace">
                    {(sim2realChart.maxD / 2).toFixed(0)}
                  </text>
                  <text x="38" y="115" textAnchor="end" fill="#71717a" fontSize="9" fontFamily="monospace">
                    0
                  </text>

                  <text x="42" y="126" fill="#71717a" fontSize="9" fontFamily="monospace">
                    0.0s
                  </text>
                  <text x="292" y="126" textAnchor="middle" fill="#71717a" fontSize="9" fontFamily="monospace">
                    {(sim2realChart.maxT / 2).toFixed(2)}s
                  </text>
                  <text x="542" y="126" textAnchor="end" fill="#71717a" fontSize="9" fontFamily="monospace">
                    {sim2realChart.maxT.toFixed(2)}s
                  </text>

                  {sim2realChart.simulatedPath && (
                    <path
                      d={sim2realChart.simulatedPath}
                      fill="none"
                      stroke="#22c55e"
                      strokeWidth="2"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                    />
                  )}

                  {sim2realChart.measuredPath && (
                    <path
                      d={sim2realChart.measuredPath}
                      fill="none"
                      stroke="#38bdf8"
                      strokeWidth="1.6"
                      strokeDasharray="4 3"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                    />
                  )}
                  {sim2realChart.measuredDots.map((pt, i) => (
                    <circle
                      key={i}
                      cx={pt.x.toFixed(1)}
                      cy={pt.y.toFixed(1)}
                      r="2.1"
                      fill="#38bdf8"
                      opacity="0.9"
                    />
                  ))}
                </svg>

                <div className="mt-1 flex flex-wrap items-center justify-between gap-2 font-mono text-[10px] tabular-nums text-zinc-500">
                  <div className="flex flex-wrap items-center gap-4">
                    <span className="inline-flex items-center gap-1.5 text-zinc-300">
                      <span className="inline-block h-0.5 w-4 border-t-2 border-dashed border-sky-400" />
                      Synthetic reference (μk {sim2realChart.data.mu_k_measured_est.toFixed(3)})
                    </span>
                    <span className="inline-flex items-center gap-1.5 text-zinc-300">
                      <span className="inline-block h-0.5 w-4 bg-emerald-400" />
                      MuJoCo Calibrated (μk {sim2realChart.data.mu_k_calibrated.toFixed(3)})
                    </span>
                  </div>
                  <span>Box model · approximate inertia</span>
                </div>
              </div>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
