import React from "react";
import {
  AbsoluteFill,
  Easing,
  interpolate,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { loadFont } from "@remotion/google-fonts/Inter";

const { fontFamily } = loadFont("normal", {
  weights: ["400", "500", "600", "700", "800"],
  subsets: ["latin", "latin-ext"],
});

export const C = {
  bg: "#F2F5F4",
  ink: "#13232A",
  muted: "#5A6A70",
  accent: "#0E5A6B",
  accentSoft: "#DCEBEE",
  ok: "#1F7A4D",
  okSoft: "#DFF1E7",
  warn: "#B5462F",
  warnSoft: "#F8E3DD",
  card: "#FFFFFF",
  line: "#D6DFE1",
};
export const FONT = fontFamily;
export const MONO = "'JetBrains Mono', 'DejaVu Sans Mono', monospace";

// Signature easing (Corporate): one curve for entrances, its mirror for exits.
export const EASE = Easing.bezier(0.2, 0, 0, 1);

/** 0 → 1 progress starting at `start` (frames), lasting `dur` frames. */
export const prog = (frame: number, start: number, dur = 15) =>
  interpolate(frame, [start, start + dur], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: EASE,
  });

/** Entrance: rises 28px and fades in. */
export const rise = (frame: number, start: number, dur = 16): React.CSSProperties => {
  const p = prog(frame, start, dur);
  return { opacity: p, transform: `translateY(${(1 - p) * 28}px)` };
};

/** Pop: scale from 0.85 with a light settle, for badges and results. */
export const pop = (frame: number, start: number): React.CSSProperties => {
  const p = interpolate(frame, [start, start + 14], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: Easing.bezier(0.175, 0.885, 0.32, 1.15),
  });
  return { opacity: Math.min(1, p * 1.5), transform: `scale(${0.85 + 0.15 * p})` };
};

/** Typewriter: the visible slice of `text` at this frame. */
export const typed = (frame: number, start: number, text: string, cps = 40) => {
  const { fps } = { fps: 30 };
  const n = Math.max(0, Math.floor(((frame - start) / fps) * cps));
  return text.slice(0, n);
};

/** Ambient layer + frame chrome shared by every scene. */
export const Stage: React.FC<{
  step?: string;
  children: React.ReactNode;
}> = ({ step, children }) => {
  const frame = useCurrentFrame();
  const { durationInFrames } = useVideoConfig();
  const t = frame / 30;
  const exit = interpolate(frame, [durationInFrames - 10, durationInFrames], [1, 0.985], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  return (
    <AbsoluteFill style={{ backgroundColor: C.bg, fontFamily, color: C.ink, overflow: "hidden" }}>
      {/* Ambient: two slow, blurred blobs drifting in counter-motion */}
      <div
        style={{
          position: "absolute",
          width: 900,
          height: 900,
          borderRadius: "50%",
          background: "radial-gradient(circle, rgba(14,90,107,0.16), rgba(14,90,107,0) 65%)",
          left: 1250 + Math.sin(t * 0.35) * 60,
          top: -300 + Math.cos(t * 0.3) * 40,
        }}
      />
      <div
        style={{
          position: "absolute",
          width: 700,
          height: 700,
          borderRadius: "50%",
          background: "radial-gradient(circle, rgba(31,122,77,0.10), rgba(31,122,77,0) 65%)",
          left: -250 - Math.sin(t * 0.3) * 50,
          top: 650 + Math.cos(t * 0.25) * 40,
        }}
      />
      <div
        style={{
          position: "absolute",
          top: 56,
          left: 96,
          right: 96,
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          fontSize: 26,
          fontWeight: 600,
          color: C.muted,
        }}
      >
        <span>
          <span style={{ color: C.accent, fontWeight: 800 }}>Interim Agents</span> · agence d'intérim pilotée par des agents IA
        </span>
        {step && <span style={{ fontVariantNumeric: "tabular-nums" }}>{step}</span>}
      </div>
      <AbsoluteFill style={{ transform: `scale(${exit})` }}>{children}</AbsoluteFill>
    </AbsoluteFill>
  );
};

export const SceneTitle: React.FC<{ kicker: string; title: string }> = ({ kicker, title }) => {
  const frame = useCurrentFrame();
  return (
    <div style={{ position: "absolute", top: 130, left: 96, right: 96 }}>
      <div
        style={{
          ...rise(frame, 0, 14),
          fontSize: 28,
          fontWeight: 700,
          letterSpacing: 3,
          textTransform: "uppercase",
          color: C.accent,
        }}
      >
        {kicker}
      </div>
      <div style={{ ...rise(frame, 4, 18), fontSize: 64, fontWeight: 800, marginTop: 10, lineHeight: 1.1 }}>
        {title}
      </div>
    </div>
  );
};

export const Card: React.FC<{ style?: React.CSSProperties; children: React.ReactNode }> = ({
  style,
  children,
}) => (
  <div
    style={{
      background: C.card,
      borderRadius: 24,
      border: `2px solid ${C.line}`,
      boxShadow: "0 18px 50px rgba(19,35,42,0.10)",
      padding: 36,
      ...style,
    }}
  >
    {children}
  </div>
);

export const Chip: React.FC<{ color?: string; bg?: string; children: React.ReactNode; style?: React.CSSProperties }> = ({
  color = C.accent,
  bg = C.accentSoft,
  children,
  style,
}) => (
  <span
    style={{
      display: "inline-flex",
      alignItems: "center",
      gap: 10,
      padding: "8px 18px",
      borderRadius: 999,
      background: bg,
      color,
      fontWeight: 700,
      fontSize: 26,
      ...style,
    }}
  >
    {children}
  </span>
);

/** Mouse cursor moving between points, with a press at `clickAt` frames. */
export const Cursor: React.FC<{
  path: { f: number; x: number; y: number }[];
  clicks: number[];
}> = ({ path, clicks }) => {
  const frame = useCurrentFrame();
  const fs = path.map((p) => p.f);
  const opt = { extrapolateLeft: "clamp" as const, extrapolateRight: "clamp" as const, easing: Easing.bezier(0.45, 0, 0.2, 1) };
  const x = interpolate(frame, fs, path.map((p) => p.x), opt);
  const y = interpolate(frame, fs, path.map((p) => p.y), opt);
  const press = clicks.reduce((s, c) => {
    const d = frame - c;
    return d >= 0 && d < 8 ? Math.min(s, 0.82 + Math.abs(d - 3) * 0.045) : s;
  }, 1);
  const ring = clicks.map((c) => frame - c).find((d) => d >= 0 && d < 16);
  const visible = prog(frame, path[0].f - 8, 8);
  return (
    <div style={{ position: "absolute", left: x, top: y, opacity: visible, pointerEvents: "none" }}>
      {ring !== undefined && (
        <div
          style={{
            position: "absolute",
            left: -30 + 0,
            top: -30,
            width: 60,
            height: 60,
            borderRadius: "50%",
            border: `4px solid ${C.accent}`,
            opacity: 1 - ring / 16,
            transform: `scale(${0.4 + ring / 12})`,
          }}
        />
      )}
      <svg width="44" height="52" viewBox="0 0 22 26" style={{ transform: `scale(${press})`, transformOrigin: "0 0", filter: "drop-shadow(0 4px 6px rgba(0,0,0,0.25))" }}>
        <path d="M1 1 L1 20 L6 15.5 L9.5 23.5 L13 22 L9.5 14 L16 14 Z" fill={C.ink} stroke="#fff" strokeWidth="1.5" strokeLinejoin="round" />
      </svg>
    </div>
  );
};
