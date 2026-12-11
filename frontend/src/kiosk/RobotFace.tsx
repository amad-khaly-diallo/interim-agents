/**
 * Simple robot face: eyes that blink at rest, sound bars while it speaks. Pure CSS animation
 * (index.css, `kiosk-*`), switched off by `prefers-reduced-motion`. Decorative: the state is
 * also given in words next to it.
 */
const BARS = [0, 1, 2, 3, 4];

export function RobotFace({ speaking }: { speaking: boolean }) {
  return (
    <svg
      viewBox="0 0 200 180"
      className="h-full w-auto"
      aria-hidden="true"
      data-speaking={speaking ? "true" : "false"}
    >
      <line x1="100" y1="6" x2="100" y2="30" className="stroke-accent" strokeWidth="6" />
      <circle cx="100" cy="8" r="7" className="fill-accent" />
      <rect
        x="12"
        y="30"
        width="176"
        height="144"
        rx="40"
        className="fill-surface stroke-accent"
        strokeWidth="7"
      />
      <g className="fill-ink">
        <rect x="56" y="74" width="26" height="30" rx="13" className="kiosk-eye" />
        <rect x="118" y="74" width="26" height="30" rx="13" className="kiosk-eye" />
      </g>
      {speaking ? (
        <g className="fill-accent">
          {BARS.map((bar) => (
            <rect
              key={bar}
              x={73 + bar * 12}
              y="122"
              width="7"
              height="28"
              rx="3.5"
              className="kiosk-wave"
            />
          ))}
        </g>
      ) : (
        <path
          d="M74 132 Q100 150 126 132"
          fill="none"
          className="stroke-accent"
          strokeWidth="7"
          strokeLinecap="round"
        />
      )}
    </svg>
  );
}
