import React from "react";
import {
  AbsoluteFill,
  Easing,
  interpolate,
  random,
  spring,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { loadFont } from "@remotion/google-fonts/Inter";
import { loadFont as loadMono } from "@remotion/google-fonts/JetBrainsMono";

const { fontFamily } = loadFont("normal", { weights: ["400", "500", "600", "700", "800", "900"], subsets: ["latin", "latin-ext"] });
const { fontFamily: mono } = loadMono("normal", { weights: ["500", "700"], subsets: ["latin"] });

export const FONT = fontFamily;
export const MONO = mono;

export const K = {
  bg: "#05121A",
  bg2: "#0A1E27",
  panel: "rgba(14,40,50,0.72)",
  stroke: "rgba(160,230,225,0.14)",
  ink: "#EAF5F4",
  muted: "#86A2A8",
  teal: "#2EC4B6",
  mint: "#7CF2C8",
  blue: "#45A9FF",
  red: "#FF5A4E",
  green: "#39D98A",
  amber: "#FFB547",
};

export const GRAD = `linear-gradient(90deg, ${K.mint}, ${K.teal} 45%, ${K.blue})`;

// Signature curves: entrances decelerate, camera moves ease both ends.
export const OUT = Easing.bezier(0.16, 1, 0.3, 1);
export const INOUT = Easing.bezier(0.65, 0, 0.35, 1);

const clamp = { extrapolateLeft: "clamp" as const, extrapolateRight: "clamp" as const };

export const p = (f: number, start: number, dur = 18, ease = OUT) =>
  interpolate(f, [start, start + dur], [0, 1], { ...clamp, easing: ease });

export const useSpring = () => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  return (delay: number, damping = 13, stiffness = 140, mass = 0.8) =>
    spring({ frame: f - delay, fps, config: { damping, stiffness, mass } });
};

/** Keyframed value with easing between keys. */
export const keys = (f: number, k: [number, number][], ease = INOUT) =>
  interpolate(f, k.map((x) => x[0]), k.map((x) => x[1]), { ...clamp, easing: ease });

/* ---------- Background: gradient, drifting dot grid, glows, grain, vignette ---------- */
export const Backdrop: React.FC<{ tint?: string }> = ({ tint = K.teal }) => {
  const f = useCurrentFrame();
  const t = f / 30;
  const seed = Math.floor(f / 2);
  return (
    <AbsoluteFill style={{ background: `radial-gradient(120% 90% at 50% 40%, ${K.bg2}, ${K.bg} 70%)` }}>
      <AbsoluteFill
        style={{
          backgroundImage: "radial-gradient(rgba(160,230,225,0.16) 1.6px, transparent 1.6px)",
          backgroundSize: "48px 48px",
          backgroundPosition: `${(t * 8) % 48}px ${(t * 5) % 48}px`,
          maskImage: "radial-gradient(70% 70% at 50% 50%, black, transparent)",
          WebkitMaskImage: "radial-gradient(70% 70% at 50% 50%, black, transparent)",
        }}
      />
      <div style={{ position: "absolute", width: 1100, height: 1100, borderRadius: "50%", left: 1150 + Math.sin(t * 0.4) * 80, top: -450 + Math.cos(t * 0.33) * 60, background: `radial-gradient(circle, ${tint}33, transparent 62%)` }} />
      <div style={{ position: "absolute", width: 900, height: 900, borderRadius: "50%", left: -380 - Math.sin(t * 0.35) * 70, top: 520 + Math.cos(t * 0.3) * 50, background: `radial-gradient(circle, ${K.blue}22, transparent 62%)` }} />
      <AbsoluteFill style={{ opacity: 0.07, mixBlendMode: "overlay" }}>
        <svg width="100%" height="100%">
          <filter id={`g${seed}`}>
            <feTurbulence type="fractalNoise" baseFrequency="0.9" numOctaves="2" seed={seed} />
          </filter>
          <rect width="100%" height="100%" filter={`url(#g${seed})`} />
        </svg>
      </AbsoluteFill>
      <AbsoluteFill style={{ background: "radial-gradient(85% 85% at 50% 50%, transparent 55%, rgba(0,0,0,0.55))" }} />
    </AbsoluteFill>
  );
};

/* ---------- Iris reveal at scene start (accent ring on the edge) ---------- */
export const Iris: React.FC<{ x?: number; y?: number; children: React.ReactNode }> = ({ x = 960, y = 540, children }) => {
  const f = useCurrentFrame();
  const r = interpolate(f, [0, 18], [0, 2300], { ...clamp, easing: Easing.bezier(0.7, 0, 0.3, 1) });
  return (
    <AbsoluteFill>
      <AbsoluteFill style={{ clipPath: `circle(${r}px at ${x}px ${y}px)` }}>{children}</AbsoluteFill>
      {f < 20 && (
        <div style={{ position: "absolute", left: x - r, top: y - r, width: 2 * r, height: 2 * r, borderRadius: "50%", border: `6px solid ${K.mint}`, boxShadow: `0 0 40px ${K.teal}`, opacity: 1 - f / 20 }} />
      )}
    </AbsoluteFill>
  );
};

/* ---------- Fade/blur out at scene end ---------- */
export const Exit: React.FC<{ dur: number; children: React.ReactNode }> = ({ dur, children }) => {
  const f = useCurrentFrame();
  const q = p(f, dur - 12, 12, Easing.in(Easing.cubic));
  return <AbsoluteFill style={{ opacity: 1 - q, filter: `blur(${q * 14}px)`, transform: `scale(${1 + q * 0.06})` }}>{children}</AbsoluteFill>;
};

/* ---------- Camera: keyframed pan/zoom + impact shake ---------- */
export const Camera: React.FC<{
  k: { f: number; x: number; y: number; s: number }[];
  shakes?: number[];
  children: React.ReactNode;
}> = ({ k, shakes = [], children }) => {
  const f = useCurrentFrame();
  const fs = k.map((a) => a.f);
  const x = interpolate(f, fs, k.map((a) => a.x), { ...clamp, easing: INOUT });
  const y = interpolate(f, fs, k.map((a) => a.y), { ...clamp, easing: INOUT });
  const s = interpolate(f, fs, k.map((a) => a.s), { ...clamp, easing: INOUT });
  let sx = 0;
  let sy = 0;
  for (const at of shakes) {
    const d = f - at;
    if (d >= 0 && d < 12) {
      const a = 14 * (1 - d / 12);
      sx += (random(`x${at}-${d}`) - 0.5) * 2 * a;
      sy += (random(`y${at}-${d}`) - 0.5) * 2 * a;
    }
  }
  return (
    <AbsoluteFill style={{ transform: `translate(${sx}px, ${sy}px) scale(${s}) translate(${-x}px, ${-y}px)`, transformOrigin: "960px 540px" }}>
      {children}
    </AbsoluteFill>
  );
};

/* ---------- Kinetic type: masked word reveal with motion blur ---------- */
export const Words: React.FC<{
  text: string;
  at: number;
  size: number;
  weight?: number;
  stagger?: number;
  out?: number;
  grad?: string[];
  style?: React.CSSProperties;
}> = ({ text, at, size, weight = 800, stagger = 3, out, grad = [], style }) => {
  const f = useCurrentFrame();
  const words = text.split(" ");
  return (
    <div style={{ display: "flex", flexWrap: "wrap", gap: `0 ${size * 0.28}px`, fontSize: size, fontWeight: weight, lineHeight: 1.08, letterSpacing: -size * 0.02, ...style }}>
      {words.map((w, i) => {
        const a = p(f, at + i * stagger, 20);
        const o = out !== undefined ? p(f, out + i * 2, 14, Easing.in(Easing.cubic)) : 0;
        const y = (1 - a) * 110 - o * 110;
        const blur = Math.abs((1 - a) * 10) + o * 10;
        const strip = (x: string) => x.replace(/[.,?!:]/g, "");
        const g = grad.map(strip).includes(strip(w));
        return (
          <span key={i} style={{ display: "inline-block", overflow: "hidden", paddingBottom: size * 0.12, marginBottom: -size * 0.12 }}>
            <span
              style={{
                display: "inline-block",
                transform: `translateY(${y}%) rotate(${(1 - a) * 6}deg)`,
                filter: `blur(${blur}px)`,
                ...(g ? { backgroundImage: GRAD, WebkitBackgroundClip: "text", backgroundClip: "text", color: "transparent" } : {}),
              }}
            >
              {w}
            </span>
          </span>
        );
      })}
    </div>
  );
};

/* ---------- Click effect: rings, particle burst, flash ---------- */
export const ClickFX: React.FC<{ x: number; y: number; at: number; color?: string }> = ({ x, y, at, color = K.mint }) => {
  const f = useCurrentFrame();
  const d = f - at;
  if (d < 0 || d > 26) return null;
  const t = d / 26;
  const e = OUT(t);
  return (
    <div style={{ position: "absolute", left: x, top: y, pointerEvents: "none" }}>
      <div style={{ position: "absolute", left: -10, top: -10, width: 20, height: 20, borderRadius: 10, background: "#fff", opacity: Math.max(0, 1 - d / 6), transform: `scale(${1 + d * 0.9})`, boxShadow: `0 0 60px ${color}` }} />
      {[0, 6].map((delay) => {
        const tt = Math.max(0, (d - delay) / 20);
        if (tt <= 0 || tt > 1) return null;
        const r = 20 + OUT(tt) * 120;
        return <div key={delay} style={{ position: "absolute", left: -r, top: -r, width: 2 * r, height: 2 * r, borderRadius: "50%", border: `${5 * (1 - tt) + 1}px solid ${color}`, opacity: 1 - tt }} />;
      })}
      {Array.from({ length: 12 }).map((_, i) => {
        const ang = (i / 12) * Math.PI * 2 + random(`a${at}${i}`) * 0.4;
        const dist = 40 + e * (90 + random(`d${at}${i}`) * 60);
        const len = 26 * (1 - t);
        return (
          <div
            key={i}
            style={{
              position: "absolute",
              left: Math.cos(ang) * dist,
              top: Math.sin(ang) * dist,
              width: len,
              height: 4,
              borderRadius: 2,
              background: i % 3 === 0 ? "#fff" : color,
              transform: `rotate(${ang}rad)`,
              transformOrigin: "0 50%",
              opacity: 1 - t,
            }}
          />
        );
      })}
    </div>
  );
};

/* ---------- Cursor with motion trail and press squash ---------- */
export const Cursor: React.FC<{ path: { f: number; x: number; y: number }[]; clicks: number[] }> = ({ path, clicks }) => {
  const f = useCurrentFrame();
  const pos = (fr: number) => {
    const fs = path.map((a) => a.f);
    return {
      x: interpolate(fr, fs, path.map((a) => a.x), { ...clamp, easing: Easing.bezier(0.5, 0, 0.15, 1) }),
      y: interpolate(fr, fs, path.map((a) => a.y), { ...clamp, easing: Easing.bezier(0.5, 0, 0.15, 1) }),
    };
  };
  const vis = p(f, path[0].f - 6, 8);
  const press = clicks.some((c) => f - c >= 0 && f - c < 6) ? 0.78 : 1;
  const arrow = (o: number, s: number, key: string, fr: number) => {
    const q = pos(fr);
    return (
      <svg key={key} width="46" height="54" viewBox="0 0 22 26" style={{ position: "absolute", left: q.x, top: q.y, opacity: o * vis, transform: `scale(${s})`, transformOrigin: "0 0", filter: "drop-shadow(0 6px 10px rgba(0,0,0,0.5))" }}>
        <path d="M1 1 L1 20 L6 15.5 L9.5 23.5 L13 22 L9.5 14 L16 14 Z" fill="#fff" stroke={K.bg} strokeWidth="1.4" strokeLinejoin="round" />
      </svg>
    );
  };
  return (
    <>
      {[4, 3, 2, 1].map((lag) => arrow(0.08 * (5 - lag), 1, `t${lag}`, f - lag * 1.5))}
      {arrow(1, press, "main", f)}
    </>
  );
};

/* ---------- RGB-split glitch (text channels + jitter + slice) ---------- */
export const Glitch: React.FC<{ on: boolean; children: React.ReactNode; strength?: number }> = ({ on, children, strength = 10 }) => {
  const f = useCurrentFrame();
  if (!on) return <>{children}</>;
  const dx = (random(`gx${f}`) - 0.5) * strength * 2;
  const dy = (random(`gy${f}`) - 0.5) * strength * 0.5;
  return (
    <div
      style={{
        transform: `translate(${dx * 0.5}px, ${dy}px) skewX(${dx * 0.3}deg)`,
        textShadow: `${dx}px 0 rgba(255,40,90,0.9), ${-dx}px 0 rgba(0,240,255,0.9)`,
      }}
    >
      {children}
    </div>
  );
};

/* ---------- Glass panel ---------- */
export const Panel: React.FC<{ style?: React.CSSProperties; glow?: string; children: React.ReactNode }> = ({ style, glow, children }) => (
  <div
    style={{
      background: K.panel,
      border: `2px solid ${glow ?? K.stroke}`,
      borderRadius: 28,
      boxShadow: `0 30px 80px rgba(0,0,0,0.45)${glow ? `, 0 0 50px ${glow}55` : ""}`,
      backdropFilter: "blur(14px)",
      padding: 36,
      color: K.ink,
      ...style,
    }}
  >
    {children}
  </div>
);

export const Pill: React.FC<{ color?: string; style?: React.CSSProperties; children: React.ReactNode }> = ({ color = K.teal, style, children }) => (
  <span style={{ display: "inline-flex", alignItems: "center", gap: 10, padding: "8px 20px", borderRadius: 999, border: `2px solid ${color}88`, background: `${color}1f`, color, fontWeight: 700, fontSize: 26, ...style }}>
    {children}
  </span>
);

export const Kicker: React.FC<{ text: string; at?: number }> = ({ text, at = 0 }) => {
  const f = useCurrentFrame();
  const a = p(f, at, 16);
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 16, opacity: a, transform: `translateX(${(1 - a) * -30}px)` }}>
      <div style={{ width: 60 * a, height: 4, background: GRAD, borderRadius: 2 }} />
      <span style={{ fontFamily: MONO, fontSize: 26, letterSpacing: 4, color: K.mint, fontWeight: 700 }}>{text}</span>
    </div>
  );
};

/** Cubic bezier point, for packets travelling along drawn paths. */
export const bez = (t: number, a: [number, number], b: [number, number], c: [number, number], d: [number, number]): [number, number] => {
  const u = 1 - t;
  return [
    u * u * u * a[0] + 3 * u * u * t * b[0] + 3 * u * t * t * c[0] + t * t * t * d[0],
    u * u * u * a[1] + 3 * u * u * t * b[1] + 3 * u * t * t * c[1] + t * t * t * d[1],
  ];
};

/** Check mark that draws itself. */
export const Check: React.FC<{ at: number; size: number; color?: string; width?: number }> = ({ at, size, color = "#fff", width = 4 }) => {
  const f = useCurrentFrame();
  const q = p(f, at, 14);
  return (
    <svg width={size} height={size} viewBox="0 0 24 24">
      <path d="M4 12.5 L10 18 L20 6" fill="none" stroke={color} strokeWidth={width} strokeLinecap="round" strokeLinejoin="round" pathLength={1} strokeDasharray={1} strokeDashoffset={1 - q} />
    </svg>
  );
};

export const CountUp: React.FC<{ to: number; at: number; dur?: number; style?: React.CSSProperties }> = ({ to, at, dur = 36, style }) => {
  const f = useCurrentFrame();
  const v = Math.round(p(f, at, dur, Easing.out(Easing.cubic)) * to);
  return <span style={{ fontVariantNumeric: "tabular-nums", ...style }}>{v}</span>;
};
