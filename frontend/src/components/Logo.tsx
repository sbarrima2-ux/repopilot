interface LogoProps {
  size?: number;
}

export function Logo({ size = 24 }: LogoProps) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 32 32"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      aria-hidden="true"
    >
      <rect
        x="1"
        y="1"
        width="30"
        height="30"
        rx="7"
        fill="var(--bg-canvas)"
        stroke="var(--border-strong)"
        strokeWidth="1.5"
      />
      <circle
        cx="16"
        cy="16"
        r="9.5"
        stroke="var(--accent)"
        strokeWidth="1.35"
        strokeDasharray="3 2.2"
        opacity="0.85"
      />
      <path
        d="M16 6.8L19.6 16L16 25.2L12.4 16L16 6.8Z"
        fill="var(--accent)"
        fillOpacity="0.18"
        stroke="var(--text-primary)"
        strokeWidth="1.35"
        strokeLinejoin="round"
      />
      <circle cx="16" cy="16" r="2.2" fill="var(--accent)" />
      <circle cx="16" cy="6.8" r="1.4" fill="var(--text-primary)" />
      <circle cx="25.2" cy="16" r="1.2" fill="var(--accent)" />
      <circle cx="6.8" cy="16" r="1.2" fill="var(--accent)" />
    </svg>
  );
}
