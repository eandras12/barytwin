import { useEffect, useRef, useState } from 'react';
import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import type { DigitalTwinResult, LayerVisibility } from '../types/twin';
import { backendNormalToThree, backendToThree } from '../utils/coords';

interface TwinViewportProps {
  twin: DigitalTwinResult | null;
  layers: LayerVisibility;
  isLoading: boolean;
}

function disposeObjectTree(root: THREE.Object3D): void {
  root.traverse((obj) => {
    if (obj instanceof THREE.Mesh || obj instanceof THREE.Line || obj instanceof THREE.Points) {
      obj.geometry.dispose();
      if (Array.isArray(obj.material)) {
        obj.material.forEach((m) => m.dispose());
      } else {
        obj.material.dispose();
      }
    }
  });
  while (root.children.length > 0) {
    root.remove(root.children[0]);
  }
}

function heatColor(t: number): THREE.Color {
  const clamped = Math.min(1, Math.max(0, t));
  const c = new THREE.Color();
  if (clamped < 0.35) {
    // Deep indigo -> cyan
    c.lerpColors(new THREE.Color('#1d4ed8'), new THREE.Color('#22d3ee'), clamped / 0.35);
  } else if (clamped < 0.7) {
    // Cyan -> amber
    c.lerpColors(new THREE.Color('#22d3ee'), new THREE.Color('#f59e0b'), (clamped - 0.35) / 0.35);
  } else {
    // Amber -> hot rose
    c.lerpColors(new THREE.Color('#f59e0b'), new THREE.Color('#f43f5e'), (clamped - 0.7) / 0.3);
  }
  return c;
}

const COACD_HULL_PALETTE = [
  '#a855f7', // purple
  '#ec4899', // pink
  '#8b5cf6', // violet
  '#06b6d4', // cyan
  '#f59e0b', // amber
  '#10b981', // emerald
  '#f97316', // orange
  '#6366f1', // indigo
];

export function TwinViewport({ twin, layers, isLoading }: TwinViewportProps) {
  const [webglFailed, setWebglFailed] = useState(false);
  const containerRef = useRef<HTMLDivElement | null>(null);
  const controlsRef = useRef<OrbitControls | null>(null);
  const groupsRef = useRef<{
    mesh: THREE.Group;
    com: THREE.Group;
    magnetic: THREE.Group;
    grasp: THREE.Group;
    coacd: THREE.Group;
  } | null>(null);
  const meshSurfaceMatRef = useRef<THREE.MeshPhysicalMaterial | null>(null);

  // Initialize Three.js renderer, scene, lights, and OrbitControls once
  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

    const scene = new THREE.Scene();
    scene.background = new THREE.Color('#0d0f13');

    const width = container.clientWidth || 640;
    const height = container.clientHeight || 420;

    const camera = new THREE.PerspectiveCamera(42, width / height, 0.005, 5);
    camera.position.set(0.15, 0.13, 0.17);

    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' });
      setWebglFailed(false);
    } catch {
      setWebglFailed(true);
      return;
    }
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(width, height);
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.15;
    container.appendChild(renderer.domElement);

    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    controls.dampingFactor = 0.08;
    controls.target.set(0, 0.032, 0);
    controls.minDistance = 0.07;
    controls.maxDistance = 0.75;
    controls.maxPolarAngle = Math.PI * 0.49;
    controls.update();
    controlsRef.current = controls;

    // Studio lighting
    const hemiLight = new THREE.HemisphereLight('#b6d4ff', '#162033', 0.9);
    scene.add(hemiLight);

    const keyLight = new THREE.DirectionalLight('#ffffff', 1.4);
    keyLight.position.set(0.3, 0.5, 0.4);
    scene.add(keyLight);

    const rimLight = new THREE.DirectionalLight('#38bdf8', 0.65);
    rimLight.position.set(-0.35, 0.25, -0.35);
    scene.add(rimLight);

    // Turntable plate & engineering grid
    const plateGeo = new THREE.CylinderGeometry(0.081, 0.081, 0.004, 64);
    const plateMat = new THREE.MeshStandardMaterial({
      color: '#16191f',
      roughness: 0.72,
      metalness: 0.25,
    });
    const plate = new THREE.Mesh(plateGeo, plateMat);
    plate.position.set(0, -0.0022, 0);
    scene.add(plate);

    const plateRingGeo = new THREE.RingGeometry(0.074, 0.075, 64);
    const plateRingMat = new THREE.MeshBasicMaterial({
      color: '#52525b',
      side: THREE.DoubleSide,
      transparent: true,
      opacity: 0.45,
    });
    const plateRing = new THREE.Mesh(plateRingGeo, plateRingMat);
    plateRing.rotation.x = -Math.PI / 2;
    plateRing.position.y = 0.0002;
    scene.add(plateRing);

    const grid = new THREE.GridHelper(0.32, 16, '#272b35', '#181b21');
    grid.position.y = -0.0042;
    scene.add(grid);

    const axes = new THREE.AxesHelper(0.055);
    axes.position.set(-0.115, 0.001, 0.115);
    scene.add(axes);

    // Inspection layer groups
    const meshGroup = new THREE.Group();
    const comGroup = new THREE.Group();
    const magneticGroup = new THREE.Group();
    const graspGroup = new THREE.Group();
    const coacdGroup = new THREE.Group();
    scene.add(meshGroup, comGroup, magneticGroup, graspGroup, coacdGroup);
    groupsRef.current = {
      mesh: meshGroup,
      com: comGroup,
      magnetic: magneticGroup,
      grasp: graspGroup,
      coacd: coacdGroup,
    };

    const resizeObserver = new ResizeObserver((entries) => {
      for (const entry of entries) {
        const w = entry.contentRect.width;
        const h = entry.contentRect.height;
        if (w > 0 && h > 0) {
          camera.aspect = w / h;
          camera.updateProjectionMatrix();
          renderer.setSize(w, h);
        }
      }
    });
    resizeObserver.observe(container);

    let rafId = 0;
    const animate = () => {
      rafId = window.requestAnimationFrame(animate);
      controls.update();
      renderer.render(scene, camera);
    };
    animate();

    return () => {
      window.cancelAnimationFrame(rafId);
      resizeObserver.disconnect();
      controls.dispose();
      if (groupsRef.current) {
        disposeObjectTree(groupsRef.current.mesh);
        disposeObjectTree(groupsRef.current.com);
        disposeObjectTree(groupsRef.current.magnetic);
        disposeObjectTree(groupsRef.current.grasp);
        disposeObjectTree(groupsRef.current.coacd);
      }
      plateGeo.dispose();
      plateMat.dispose();
      plateRingGeo.dispose();
      plateRingMat.dispose();
      grid.dispose();
      axes.dispose();
      renderer.dispose();
      if (renderer.domElement.parentNode === container) {
        container.removeChild(renderer.domElement);
      }
      groupsRef.current = null;
      meshSurfaceMatRef.current = null;
    };
  }, []);

  // Rebuild geometry & overlays when `twin` changes
  useEffect(() => {
    const groups = groupsRef.current;
    if (!groups) return;

    disposeObjectTree(groups.mesh);
    disposeObjectTree(groups.com);
    disposeObjectTree(groups.magnetic);
    disposeObjectTree(groups.grasp);
    disposeObjectTree(groups.coacd);
    meshSurfaceMatRef.current = null;

    if (!twin) return;

    // 1. MESH LAYER
    const { vertices, faces } = twin.geometry;
    if (vertices.length > 0 && faces.length > 0) {
      const positions = new Float32Array(vertices.length * 3);
      for (let i = 0; i < vertices.length; i++) {
        const [tx, ty, tz] = backendToThree(vertices[i]);
        positions[i * 3] = tx;
        positions[i * 3 + 1] = ty;
        positions[i * 3 + 2] = tz;
      }

      const indices: number[] = [];
      for (let i = 0; i < faces.length; i++) {
        indices.push(faces[i][0], faces[i][1], faces[i][2]);
      }

      const geo = new THREE.BufferGeometry();
      geo.setAttribute('position', new THREE.BufferAttribute(positions, 3));
      geo.setIndex(indices);
      geo.computeVertexNormals();

      const surfaceMat = new THREE.MeshPhysicalMaterial({
        color: '#334155',
        emissive: '#0c192c',
        roughness: 0.38,
        metalness: 0.25,
        transparent: true,
        opacity: 0.68,
        side: THREE.DoubleSide,
      });
      meshSurfaceMatRef.current = surfaceMat;

      const mesh = new THREE.Mesh(geo, surfaceMat);
      groups.mesh.add(mesh);

      const edgesGeo = new THREE.EdgesGeometry(geo, 18);
      const edgesMat = new THREE.LineBasicMaterial({
        color: '#22d3ee',
        transparent: true,
        opacity: 0.45,
      });
      groups.mesh.add(new THREE.LineSegments(edgesGeo, edgesMat));
    }

    // 2. CENTER OF MASS (CoM) LAYER
    const [cx, cy, cz] = backendToThree(twin.physics_com.com_m);
    const comSphere = new THREE.Mesh(
      new THREE.SphereGeometry(0.005, 24, 24),
      new THREE.MeshStandardMaterial({
        color: '#f59e0b',
        emissive: '#f59e0b',
        emissiveIntensity: 0.85,
        roughness: 0.2,
      })
    );
    comSphere.position.set(cx, cy, cz);
    groups.com.add(comSphere);

    const comHalo = new THREE.Mesh(
      new THREE.SphereGeometry(0.009, 24, 24),
      new THREE.MeshBasicMaterial({
        color: '#fbbf24',
        transparent: true,
        opacity: 0.22,
        depthWrite: false,
      })
    );
    comHalo.position.set(cx, cy, cz);
    groups.com.add(comHalo);

    // Plumb-line from CoM straight down to y = 0 turntable plane
    const plumbGeo = new THREE.BufferGeometry().setFromPoints([
      new THREE.Vector3(cx, cy, cz),
      new THREE.Vector3(cx, 0.0005, cz),
    ]);
    const plumbMat = new THREE.LineBasicMaterial({
      color: '#f59e0b',
      transparent: true,
      opacity: 0.85,
    });
    groups.com.add(new THREE.Line(plumbGeo, plumbMat));

    const targetRing = new THREE.Mesh(
      new THREE.RingGeometry(0.004, 0.0065, 32),
      new THREE.MeshBasicMaterial({
        color: '#f59e0b',
        side: THREE.DoubleSide,
        transparent: true,
        opacity: 0.9,
      })
    );
    targetRing.rotation.x = -Math.PI / 2;
    targetRing.position.set(cx, 0.0006, cz);
    groups.com.add(targetRing);

    // Flipped CoM cross-validation marker (subtle white wireframe)
    if (twin.physics_com.com_flipped_m) {
      const [fx, fy, fz] = backendToThree(twin.physics_com.com_flipped_m);
      const flippedMarker = new THREE.Mesh(
        new THREE.SphereGeometry(0.0032, 14, 14),
        new THREE.MeshBasicMaterial({ color: '#fde68a', wireframe: true })
      );
      flippedMarker.position.set(fx, fy, fz);
      groups.com.add(flippedMarker);
    }

    // 3. MAGNETIC X-RAY LAYER (Cylindrical Heatmap + Localized Dipole)
    const samples = twin.magnetic_xray.samples;
    const maxMag = Math.max(twin.magnetic_xray.max_anomaly_uT, 1e-6);
    if (samples.length > 0) {
      const ptPos = new Float32Array(samples.length * 3);
      const ptCol = new Float32Array(samples.length * 3);
      for (let i = 0; i < samples.length; i++) {
        const s = samples[i];
        const [sx, sy, sz] = backendToThree(s.pos_m);
        ptPos[i * 3] = sx;
        ptPos[i * 3 + 1] = sy;
        ptPos[i * 3 + 2] = sz;
        const c = heatColor(s.magnitude_uT / maxMag);
        ptCol[i * 3] = c.r;
        ptCol[i * 3 + 1] = c.g;
        ptCol[i * 3 + 2] = c.b;
      }
      const ptsGeo = new THREE.BufferGeometry();
      ptsGeo.setAttribute('position', new THREE.BufferAttribute(ptPos, 3));
      ptsGeo.setAttribute('color', new THREE.BufferAttribute(ptCol, 3));
      const ptsMat = new THREE.PointsMaterial({
        size: 0.0055,
        vertexColors: true,
        transparent: true,
        opacity: 0.85,
        sizeAttenuation: true,
      });
      groups.magnetic.add(new THREE.Points(ptsGeo, ptsMat));
    }

    // Localized dipole core + moment vector arrow
    if (twin.magnetic_xray.dipole) {
      const [dx, dy, dz] = backendToThree(twin.magnetic_xray.dipole.position_m);
      const dipoleCore = new THREE.Mesh(
        new THREE.OctahedronGeometry(0.006, 0),
        new THREE.MeshStandardMaterial({
          color: '#f43f5e',
          emissive: '#e11d48',
          emissiveIntensity: 0.9,
          roughness: 0.2,
        })
      );
      dipoleCore.position.set(dx, dy, dz);
      groups.magnetic.add(dipoleCore);

      const dipoleHalo = new THREE.Mesh(
        new THREE.SphereGeometry(0.011, 20, 20),
        new THREE.MeshBasicMaterial({
          color: '#fb7185',
          transparent: true,
          opacity: 0.22,
          depthWrite: false,
        })
      );
      dipoleHalo.position.set(dx, dy, dz);
      groups.magnetic.add(dipoleHalo);

      const [mx, my, mz] = backendNormalToThree(twin.magnetic_xray.dipole.moment_Am2);
      const momentDir = new THREE.Vector3(mx, my, mz);
      if (momentDir.lengthSq() > 1e-12) {
        momentDir.normalize();
        const arrow = new THREE.ArrowHelper(
          momentDir,
          new THREE.Vector3(dx, dy, dz),
          0.028,
          0xf43f5e,
          0.008,
          0.005
        );
        groups.magnetic.add(arrow);
      }
    }

    // 4. ROBOT GRASP LAYER (Force-Closure Contacts, Pads, Friction Cones)
    const grasp = twin.grasp_synthesis.best_grasp;

    if (grasp) {
      const p1 = new THREE.Vector3(...backendToThree(grasp.p1_m));
      const p2 = new THREE.Vector3(...backendToThree(grasp.p2_m));
      const n1 = new THREE.Vector3(...backendNormalToThree(grasp.n1)).normalize();
      const n2 = new THREE.Vector3(...backendNormalToThree(grasp.n2)).normalize();

      const contactMat = new THREE.MeshStandardMaterial({
        color: '#10b981',
        emissive: '#059669',
        emissiveIntensity: 0.75,
        roughness: 0.25,
      });

      const padMat = new THREE.MeshStandardMaterial({
        color: '#34d399',
        roughness: 0.4,
        metalness: 0.2,
        transparent: true,
        opacity: 0.85,
      });

      const halfAngleRad = THREE.MathUtils.degToRad(
        Math.min(75, Math.max(5, twin.grasp_synthesis.friction_cone_half_angle_deg))
      );
      const coneHeight = 0.014;
      const coneRadius = Math.tan(halfAngleRad) * coneHeight;
      const coneMat = new THREE.MeshBasicMaterial({
        color: '#10b981',
        transparent: true,
        opacity: 0.22,
        side: THREE.DoubleSide,
        depthWrite: false,
      });

      const yAxis = new THREE.Vector3(0, 1, 0);

      for (const [pt, normal] of [
        [p1, n1],
        [p2, n2],
      ] as const) {
        // Contact dot
        const dot = new THREE.Mesh(new THREE.SphereGeometry(0.0036, 18, 18), contactMat);
        dot.position.copy(pt);
        groups.grasp.add(dot);

        // Parallel-jaw finger pad offset along outward normal
        const pad = new THREE.Mesh(new THREE.BoxGeometry(0.016, 0.004, 0.016), padMat);
        pad.quaternion.setFromUnitVectors(yAxis, normal);
        pad.position.copy(pt).addScaledVector(normal, 0.005);
        groups.grasp.add(pad);

        // Friction cone (apex at contact point, opening inward toward object)
        const inward = normal.clone().negate();
        const coneGeo = new THREE.ConeGeometry(coneRadius, coneHeight, 24, 1, true);
        // Move cone apex to origin and extend along +Y, then rotate +Y -> inward
        coneGeo.translate(0, -coneHeight / 2, 0);
        coneGeo.rotateX(Math.PI);
        const cone = new THREE.Mesh(coneGeo, coneMat);
        cone.quaternion.setFromUnitVectors(yAxis, inward);
        cone.position.copy(pt);
        groups.grasp.add(cone);
      }

      // Grasp axis line connecting p1 and p2
      const axisGeo = new THREE.BufferGeometry().setFromPoints([p1, p2]);
      const axisMat = new THREE.LineBasicMaterial({
        color: '#34d399',
        transparent: true,
        opacity: 0.85,
      });
      groups.grasp.add(new THREE.Line(axisGeo, axisMat));
    }

    // 5. CoACD CONVEX COLLISION DECOMPOSITION LAYER
    const coacdHulls = twin.coacd_collision?.hulls ?? [];
    for (let hIdx = 0; hIdx < coacdHulls.length; hIdx++) {
      const hull = coacdHulls[hIdx];
      if (!hull.vertices.length || !hull.faces.length) continue;

      const hullPositions = new Float32Array(hull.vertices.length * 3);
      for (let i = 0; i < hull.vertices.length; i++) {
        const [tx, ty, tz] = backendToThree(hull.vertices[i]);
        hullPositions[i * 3] = tx;
        hullPositions[i * 3 + 1] = ty;
        hullPositions[i * 3 + 2] = tz;
      }

      const hullIndices: number[] = [];
      for (let i = 0; i < hull.faces.length; i++) {
        hullIndices.push(hull.faces[i][0], hull.faces[i][1], hull.faces[i][2]);
      }

      const hullGeo = new THREE.BufferGeometry();
      hullGeo.setAttribute('position', new THREE.BufferAttribute(hullPositions, 3));
      hullGeo.setIndex(hullIndices);
      hullGeo.computeVertexNormals();

      const colorHex = COACD_HULL_PALETTE[(hull.index ?? hIdx) % COACD_HULL_PALETTE.length];
      const hullMat = new THREE.MeshStandardMaterial({
        color: colorHex,
        emissive: colorHex,
        emissiveIntensity: 0.22,
        roughness: 0.35,
        metalness: 0.15,
        transparent: true,
        opacity: 0.42,
        depthWrite: false,
        polygonOffset: true,
        polygonOffsetFactor: -1,
        polygonOffsetUnits: -1,
        side: THREE.DoubleSide,
      });
      groups.coacd.add(new THREE.Mesh(hullGeo, hullMat));

      const hullEdgesGeo = new THREE.EdgesGeometry(hullGeo, 15);
      const hullEdgesMat = new THREE.LineBasicMaterial({
        color: colorHex,
        transparent: true,
        opacity: 0.9,
      });
      groups.coacd.add(new THREE.LineSegments(hullEdgesGeo, hullEdgesMat));
    }

    // Reframe camera target cleanly on object center
    if (controlsRef.current) {
      const h = twin.geometry.dimensions_m[2] ?? 0.06;
      controlsRef.current.target.set(0, h * 0.5, 0);
      controlsRef.current.update();
    }
  }, [twin]);

  // Toggle visibility without rebuilding geometries
  useEffect(() => {
    const groups = groupsRef.current;
    if (!groups) return;
    groups.mesh.visible = layers.mesh;
    groups.com.visible = layers.com;
    groups.magnetic.visible = layers.magnetic;
    groups.grasp.visible = layers.grasp;
    groups.coacd.visible = layers.coacd;

    if (meshSurfaceMatRef.current) {
      const xrayMode = layers.com || layers.magnetic || layers.coacd;
      meshSurfaceMatRef.current.opacity = xrayMode ? 0.52 : 0.9;
      meshSurfaceMatRef.current.needsUpdate = true;
    }
  }, [layers, twin]);

  return (
    <div className="relative flex h-full w-full flex-1 flex-col overflow-hidden bg-[#0d0f13]">
      {/* 3D Canvas Mount */}
      <div ref={containerRef} className="h-full w-full" />

      {webglFailed && (
        <div role="alert" className="absolute inset-0 grid place-items-center text-xs text-amber-300">
          WebGL unavailable. Scan data is still available in the inspector.
        </div>
      )}

      {/* Minimal Top-Left Viewport Overlay (No Card Chrome) */}
      <div className="pointer-events-none absolute left-3 top-2.5 flex flex-col gap-0.5">
        <div className="text-xs font-medium tracking-tight text-zinc-200">
          {twin ? twin.name : isLoading ? 'Loading Digital Twin...' : 'No Twin Loaded'}
        </div>
        <div className="font-mono text-[10px] text-zinc-500">
          {twin
            ? `${twin.geometry.vertices.length} verts · ${twin.geometry.faces.length} tris · Z-UP → Y-UP`
            : 'Z-UP API → Y-UP THREE.JS'}
        </div>
      </div>

      {/* Minimal Bottom-Left Monospace Readout Strip (0 Badge Clutter) */}
      {twin && (
        <div className="pointer-events-none absolute bottom-2.5 left-3 right-3 flex flex-wrap items-center gap-x-4 gap-y-1 font-mono text-[10px] tabular-nums text-zinc-400">
          {layers.com && (
            <span className="inline-flex items-center gap-1.5">
              <span className="h-1.5 w-1.5 rounded-full bg-amber-400" />
              CoM [{twin.physics_com.com_m.map((v) => (v * 1000).toFixed(1)).join(', ')}] mm
            </span>
          )}
          {layers.magnetic && twin.magnetic_xray.dipole && (
            <span className="inline-flex items-center gap-1.5">
              <span className="h-1.5 w-1.5 rounded-full bg-rose-400" />
              Dipole [{twin.magnetic_xray.dipole.position_m.map((v) => (v * 1000).toFixed(1)).join(', ')}] mm · R²{' '}
              {twin.magnetic_xray.dipole.r2.toFixed(3)}
            </span>
          )}
          {layers.grasp && twin.grasp_synthesis.best_grasp && (
            <span className="inline-flex items-center gap-1.5">
              <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" />
              Grasp W {(twin.grasp_synthesis.best_grasp.width_m * 1000).toFixed(1)} mm · θ{' '}
              {twin.grasp_synthesis.friction_cone_half_angle_deg.toFixed(1)}°
            </span>
          )}
          {layers.coacd && twin.coacd_collision && (
            <span className="inline-flex items-center gap-1.5">
              <span className="h-1.5 w-1.5 rounded-full bg-violet-400" />
              CoACD {twin.coacd_collision.hull_count}h · {twin.coacd_collision.total_volume_cm3.toFixed(1)} cm³
            </span>
          )}
        </div>
      )}
    </div>
  );
}
