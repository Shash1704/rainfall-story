"use client";

import { Billboard, OrbitControls, Ring, Circle, useTexture } from "@react-three/drei";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import React, { Suspense, useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import type { Grid } from "@/lib/grid";
import { rampRGB, RAIN_ALPHA, type Ramp } from "@/lib/colors";

const D2R = Math.PI / 180;
type OrbitControlsImpl = React.ComponentRef<typeof OrbitControls>;

/** lat/lon → position on a sphere matching three's SphereGeometry UV layout (u=0 at lon −180). */
export function toXYZ(lat: number, lon: number, r = 1): THREE.Vector3 {
  const phi = (lon + 180) * D2R;
  const theta = (90 - lat) * D2R;
  return new THREE.Vector3(-r * Math.cos(phi) * Math.sin(theta), r * Math.cos(theta), r * Math.sin(phi) * Math.sin(theta));
}

export type Marker = {
  id: string;
  name: string;
  lat: number;
  lon: number;
  color: string;
  agreement: number | null; // 0–100 → ring arc
};

export type GlobeProps = {
  markers: Marker[];
  selected: string | null;
  onSelect: (id: string) => void;
  focus: { lat: number; lon: number; zoom?: number };
  overlay?: { grid: Grid; ramp: Ramp; opacity?: number } | null;
  clouds?: Grid | null;
  interactive?: boolean;
  texture?: "4k" | "2k";
};

function Earth({ texture }: { texture: "4k" | "2k" }) {
  const map = useTexture(`/textures/earth_${texture}.jpg`, (t) => {
    const tex = Array.isArray(t) ? t[0] : t;
    tex.colorSpace = THREE.SRGBColorSpace;
    tex.anisotropy = 8;
  });
  return (
    <mesh>
      <sphereGeometry args={[1, 128, 96]} />
      <meshStandardMaterial map={map} roughness={0.95} metalness={0} />
    </mesh>
  );
}

function Atmosphere() {
  const mat = useMemo(
    () =>
      new THREE.ShaderMaterial({
        transparent: true,
        side: THREE.FrontSide,
        depthWrite: false,
        uniforms: {},
        vertexShader: `varying vec3 vN; varying vec3 vP;
          void main(){ vN = normalize(normalMatrix*normal); vec4 p = modelViewMatrix*vec4(position,1.); vP = p.xyz; gl_Position = projectionMatrix*p; }`,
        fragmentShader: `varying vec3 vN; varying vec3 vP;
          void main(){ float f = pow(1.0 - max(dot(normalize(-vP), vN), 0.0), 3.0);
            gl_FragColor = vec4(1.0, 1.0, 1.0, f * 0.75); }`,
      }),
    [],
  );
  return (
    <mesh material={mat} scale={1.025} renderOrder={3}>
      <sphereGeometry args={[1, 64, 48]} />
    </mesh>
  );
}

function gridTexture(g: Grid, color: (v: number) => [number, number, number, number]): THREE.DataTexture {
  const data = new Uint8Array(g.nlat * g.nlon * 4);
  for (let i = 0; i < g.values.length; i++) {
    const v = g.values[i];
    if (!Number.isFinite(v)) continue;
    const [r, gg, b, a] = color(v);
    data.set([r, gg, b, a], i * 4);
  }
  const t = new THREE.DataTexture(data, g.nlon, g.nlat, THREE.RGBAFormat);
  t.colorSpace = THREE.SRGBColorSpace;
  t.needsUpdate = true;
  return t;
}

/** A partial sphere exactly covering the grid's cells, textured with the grid. */
function GridLayer({ grid, color, radius, smooth = false, opacity = 1 }: { grid: Grid; color: (v: number) => [number, number, number, number]; radius: number; smooth?: boolean; opacity?: number }) {
  const tex = useMemo(() => {
    const t = gridTexture(grid, color);
    t.magFilter = smooth ? THREE.LinearFilter : THREE.NearestFilter;
    t.minFilter = THREE.LinearFilter;
    return t;
  }, [grid, color, smooth]);
  useEffect(() => () => tex.dispose(), [tex]);
  const lonW = grid.lon0 - grid.dlon / 2;
  const latS = grid.lat0 - grid.dlat / 2;
  const latN = latS + grid.nlat * grid.dlat;
  const lonSpan = grid.nlon * grid.dlon;
  const args = useMemo(
    () =>
      [radius, Math.max(8, Math.round(grid.nlon / 2)), Math.max(8, Math.round(grid.nlat / 2)), (((lonW + 180) % 360) + 360) % 360 * D2R, lonSpan * D2R, (90 - latN) * D2R, (latN - latS) * D2R] as const,
    [radius, grid.nlon, grid.nlat, lonW, lonSpan, latN, latS],
  );
  return (
    <mesh renderOrder={2}>
      <sphereGeometry args={args} />
      <meshBasicMaterial map={tex} transparent opacity={opacity} depthWrite={false} polygonOffset polygonOffsetFactor={-2} />
    </mesh>
  );
}

function MarkerMesh({ m, selected, onSelect }: { m: Marker; selected: boolean; onSelect: (id: string) => void }) {
  const [hover, setHover] = useState(false);
  const pos = useMemo(() => toXYZ(m.lat, m.lon, 1.012), [m.lat, m.lon]);
  const s = selected ? 1.35 : hover ? 1.15 : 1;
  const arc = m.agreement === null ? 0 : (m.agreement / 100) * Math.PI * 2;
  return (
    <Billboard position={pos}>
      <group
        scale={s}
        onClick={(e) => {
          e.stopPropagation();
          onSelect(m.id);
        }}
        onPointerOver={(e) => {
          e.stopPropagation();
          setHover(true);
          document.body.style.cursor = "pointer";
        }}
        onPointerOut={() => {
          setHover(false);
          document.body.style.cursor = "";
        }}
      >
        <Circle args={[0.02, 32]}>
          <meshBasicMaterial color="#ffffff" transparent opacity={0.28} depthWrite={false} />
        </Circle>
        <Circle args={[0.013, 32]} position={[0, 0, 0.0005]}>
          <meshBasicMaterial color="#ffffff" transparent opacity={0.55} depthWrite={false} />
        </Circle>
        {/* agreement ring: arc length = agreement score */}
        {arc > 0 ? (
          <Ring args={[0.0138, 0.0162, 48, 1, Math.PI / 2, -arc]} position={[0, 0, 0.001]}>
            <meshBasicMaterial color={selected ? "#424242" : "#5a7486"} transparent opacity={0.9} depthWrite={false} side={THREE.DoubleSide} />
          </Ring>
        ) : null}
        <Circle args={[0.0068, 32]} position={[0, 0, 0.0015]}>
          <meshBasicMaterial color={m.color} depthWrite={false} />
        </Circle>
        <Ring args={[0.0068, 0.0086, 32]} position={[0, 0, 0.0016]}>
          <meshBasicMaterial color="#ffffff" depthWrite={false} />
        </Ring>
      </group>
    </Billboard>
  );
}

function CameraRig({ focus, controls }: { focus: GlobeProps["focus"]; controls: React.RefObject<OrbitControlsImpl | null> }) {
  const { camera, invalidate } = useThree();
  const goal = useRef(new THREE.Vector3());
  const animating = useRef(false);
  useEffect(() => {
    const dist = focus.zoom ?? 3.3;
    goal.current.copy(toXYZ(focus.lat, focus.lon, dist));
    animating.current = true;
    invalidate();
  }, [focus.lat, focus.lon, focus.zoom, invalidate]);
  useFrame((_, dt) => {
    if (!animating.current) return;
    const reduce = typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const k = reduce ? 1 : 1 - Math.exp(-dt * 3.2);
    // slerp direction, lerp distance → great-circle flight
    const from = camera.position.clone();
    const r0 = from.length();
    const r1 = goal.current.length();
    const dir = from.normalize().lerp(goal.current.clone().normalize(), k).normalize();
    camera.position.copy(dir.multiplyScalar(r0 + (r1 - r0) * k));
    camera.lookAt(0, 0, 0);
    controls.current?.update();
    if (camera.position.distanceTo(goal.current) < 0.002) animating.current = false;
    invalidate();
  });
  return null;
}

export default function Globe({ markers, selected, onSelect, focus, overlay, clouds, interactive = true, texture = "4k" }: GlobeProps) {
  const controls = useRef<OrbitControlsImpl | null>(null);
  const [hi, setHi] = useState(false);
  const first = useRef(true);
  useEffect(() => {
    if (first.current) {
      first.current = false;
      return;
    }
    const t = window.setTimeout(() => setHi(true), 0);
    return () => window.clearTimeout(t);
  }, [focus.lat, focus.lon, focus.zoom]);
  const overlayColor = useMemo(() => {
    if (!overlay) return null;
    const a = Math.round((overlay.opacity ?? 0.82) * 255);
    return (v: number) => [...rampRGB(overlay.ramp, v), a] as [number, number, number, number];
  }, [overlay]);
  const cloudColor = useMemo(
    () => (v: number) => {
      const t = Math.min(1, Math.max(0, (v - RAIN_ALPHA.lo) / (RAIN_ALPHA.hi - RAIN_ALPHA.lo)));
      return [255, 255, 255, Math.round(t ** 1.2 * 150)] as [number, number, number, number];
    },
    [],
  );
  const start = useMemo(() => toXYZ(focus.lat, focus.lon, focus.zoom ?? 3.3), []); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <Canvas
      frameloop="demand"
      dpr={[1, 2]}
      camera={{ position: [start.x, start.y, start.z], fov: 35, near: 0.1, far: 20 }}
      gl={{ antialias: true, alpha: true, powerPreference: "high-performance" }}
      onPointerMissed={() => (document.body.style.cursor = "")}
      aria-hidden
    >
      <ambientLight intensity={1.55} />
      <directionalLight position={[3, 2, 4]} intensity={0.9} />
      <Suspense
        fallback={
          <mesh>
            <sphereGeometry args={[1, 64, 48]} />
            <meshStandardMaterial color="#b9d3d8" roughness={1} />
          </mesh>
        }
      >
        {/* 2k first; the 4k texture is fetched and uploaded only once the user interacts */}
        {hi && texture === "4k" ? (
          <Suspense fallback={<Earth texture="2k" />}>
            <Earth texture="4k" />
          </Suspense>
        ) : (
          <Earth texture="2k" />
        )}
      </Suspense>
      {overlay && overlayColor ? <GridLayer grid={overlay.grid} color={overlayColor} radius={1.0015} /> : null}
      {clouds ? <GridLayer grid={clouds} color={cloudColor} radius={1.02} smooth /> : null}
      <Atmosphere />
      {markers.map((m) => (
        <MarkerMesh key={m.id} m={m} selected={m.id === selected} onSelect={onSelect} />
      ))}
      <OrbitControls
        ref={controls}
        enabled={interactive}
        enablePan={false}
        enableDamping
        dampingFactor={0.08}
        rotateSpeed={0.45}
        minDistance={1.7}
        maxDistance={5}
        zoomSpeed={0.6}
        onStart={() => setHi(true)}
      />
      <CameraRig focus={focus} controls={controls} />
    </Canvas>
  );
}
