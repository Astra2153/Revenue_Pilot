/** The RevenuePilot mark and wordmark, drawn inline so the text follows light and dark mode. */
export default function Logo({ size = 36, markOnly = false }: { size?: number; markOnly?: boolean }) {
  return (
    <span className="inline-flex items-center gap-2.5" role="img" aria-label="RevenuePilot">
      <svg viewBox="0 0 90 90" width={size} height={size} aria-hidden="true">
        <rect width="90" height="90" rx="20" fill="var(--rp-logo-tile)" />
        <rect x="20" y="57" width="12" height="18" rx="2" fill="#f472b6" />
        <rect x="38" y="45" width="12" height="30" rx="2" fill="#ec4899" />
        <rect x="56" y="29" width="12" height="46" rx="2" fill="#dc2626" />
        <path d="M60 27 L78 9 L78 21 L90 21 L90 33 L68 33 Z" fill="#ef4444" />
      </svg>
      {!markOnly && (
        <span className="rp-display font-bold text-lg leading-none" aria-hidden="true">
          Revenue<span style={{ color: "var(--rp-signal-text)" }}>Pilot</span>
        </span>
      )}
    </span>
  )
}
