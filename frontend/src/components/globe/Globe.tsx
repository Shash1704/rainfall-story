"use client";

import { BASE_PATH } from "@/lib/api";
import { Billboard, Circle, Html, OrbitControls, Ring, useTexture } from "@react-three/drei";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import React, { Suspense, useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import type { Grid } from "@/lib/grid";
import { RAIN_ALPHA, type Ramp } from "@/lib/colors";
import { edgeAlpha, intensity, layerPixels } from "@/lib/smooth";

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
  /** Shown under a marker's name on hover, e.g. "Click to open its story". */
  actionHint?: string;
};

function Earth({ texture }: { texture: "4k" | "2k" }) {
  const map = useTexture(`${BASE_PATH}/textures/earth_${texture}.jpg`, (t) => {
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

/** A partial sphere exactly covering the grid's extent, textured with pre-coloured RGBA pixels. */
function GridLayer({ grid, pixels, radius, order = 2 }: { grid: Grid; pixels: Uint8ClampedArray<ArrayBuffer>; radius: number; order?: number }) {
  const tex = useMemo(() => {
    const t = new THREE.DataTexture(pixels, grid.nlon, grid.nlat, THREE.RGBAFormat);
    t.colorSpace = THREE.SRGBColorSpace;
    t.magFilter = THREE.LinearFilter;
    t.minFilter = THREE.LinearFilter;
    t.anisotropy = 4;
    t.needsUpdate = true;
    return t;
  }, [grid, pixels]);
  useEffect(() => () => tex.dispose(), [tex]);
  const lonW = grid.lon0 - grid.dlon / 2;
  const latS = grid.lat0 - grid.dlat / 2;
  const latN = latS + grid.nlat * grid.dlat;
  const lonSpan = grid.nlon * grid.dlon;
  const args = useMemo(
    () =>
      [radius, Math.max(16, Math.round(lonSpan / 2)), Math.max(16, Math.round((latN - latS) / 2)), (((lonW + 180) % 360) + 360) % 360 * D2R, lonSpan * D2R, (90 - latN) * D2R, (latN - latS) * D2R] as const,
    [radius, lonW, lonSpan, latN, latS],
  );
  return (
    <mesh renderOrder={order}>
      <sphereGeometry args={args} />
      <meshBasicMaterial map={tex} transparent premultipliedAlpha={false} depthWrite={false} polygonOffset polygonOffsetFactor={-2} />
    </mesh>
  );
}

let glowTex: THREE.CanvasTexture | null = null;
/** Soft white radial glow, drawn once. */
function glow(): THREE.CanvasTexture {
  if (glowTex) return glowTex;
  const c = document.createElement("canvas");
  c.width = c.height = 128;
  const g = c.getContext("2d")!;
  const r = g.createRadialGradient(64, 64, 0, 64, 64, 64);
  r.addColorStop(0, "rgba(255,255,255,0.95)");
  r.addColorStop(0.18, "rgba(255,255,255,0.75)");
  r.addColorStop(0.45, "rgba(255,255,255,0.22)");
  r.addColorStop(1, "rgba(255,255,255,0)");
  g.fillStyle = r;
  g.fillRect(0, 0, 128, 128);
  glowTex = new THREE.CanvasTexture(c);
  glowTex.colorSpace = THREE.SRGBColorSpace;
  return glowTex;
}

function MarkerMesh({ m, selected, onSelect, actionHint }: { m: Marker; selected: boolean; onSelect: (id: string) => void; actionHint?: string }) {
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
        {/* glow + white core (reference style); inner dot = category colour; arc = agreement */}
        <mesh>
          <planeGeometry args={[0.036, 0.036]} />
          <meshBasicMaterial map={glow()} transparent depthWrite={false} opacity={selected || hover ? 0.95 : 0.6} />
        </mesh>
        {arc > 0 ? (
          <Ring args={[0.0094, 0.0112, 48, 1, Math.PI / 2, -arc]} position={[0, 0, 0.0005]}>
            <meshBasicMaterial color={selected ? "#424242" : "#ffffff"} transparent opacity={selected ? 0.95 : 0.9} depthWrite={false} side={THREE.DoubleSide} />
          </Ring>
        ) : null}
        <Circle args={[0.0068, 32]} position={[0, 0, 0.001]}>
          <meshBasicMaterial color="#ffffff" depthWrite={false} />
        </Circle>
        <Circle args={[0.0042, 32]} position={[0, 0, 0.0015]}>
          <meshBasicMaterial color={m.color} depthWrite={false} />
        </Circle>
        {hover ? (
          <Html position={[0, 0.02, 0]} center zIndexRange={[30, 30]} style={{ pointerEvents: "none" }}>
            <div className="whitespace-nowrap rounded-full bg-ink px-2.5 py-1 text-[11.5px] font-medium text-white shadow-md -translate-y-1/2">
              {m.name}
              {actionHint ? <span className="ml-1.5 font-normal text-white/70">· {actionHint}</span> : null}
            </div>
          </Html>
        ) : null}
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

export default function Globe({ markers, selected, onSelect, focus, overlay, clouds, interactive = true, texture = "4k", actionHint }: GlobeProps) {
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
  // Smoothed for display. Near-normal values fade towards the relief; strong anomalies tint it.
  // Cached per (grid, ramp, opacity): callers may pass a fresh `overlay` object every render.
  const oGrid = overlay?.grid ?? null;
  const oRamp = overlay?.ramp ?? null;
  const oMax = overlay?.opacity ?? 0.9;
  const oRampKey = oRamp ? `${oRamp.stops.join(",")}|${oRamp.colors.join(",")}` : "";
  const over = useMemo(() => {
    if (!oGrid || !oRamp) return null;
    return layerPixels(oGrid, oRamp, `globe:${oMax}`, (v, c) => edgeAlpha(c) * oMax * (0.5 + 0.5 * intensity(oRamp, v) ** 0.7), { sigma: 1.1 });
  }, [oGrid, oRampKey, oMax]); // eslint-disable-line react-hooks/exhaustive-deps
  const cloud = useMemo(() => {
    if (!clouds) return null;
    const ramp: Ramp = { stops: [0, 1], colors: ["#ffffff", "#ffffff"] };
    return layerPixels(clouds, ramp, "clouds", (v) => {
      const t = Math.min(1, Math.max(0, (v - RAIN_ALPHA.lo) / (RAIN_ALPHA.hi - RAIN_ALPHA.lo)));
      return t ** 1.2 * 0.6;
    }, { sigma: 1.2 });
  }, [clouds]);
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
      {over ? <GridLayer grid={over.f} pixels={over.px} radius={1.0015} /> : null}
      {cloud ? <GridLayer grid={cloud.f} pixels={cloud.px} radius={1.02} order={4} /> : null}
      <Atmosphere />
      {markers.map((m) => (
        <MarkerMesh key={m.id} m={m} selected={m.id === selected} onSelect={onSelect} actionHint={actionHint} />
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
