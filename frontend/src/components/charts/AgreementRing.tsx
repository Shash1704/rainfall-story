/** Agreement score ring (agreement_v1): arc length = score / 100. */
export function AgreementRing({ score, label, size = 88, sources }: { score: number | null; label: string; size?: number; sources?: string[] }) {
  const r = size / 2 - 7;
  const c = 2 * Math.PI * r;
  const f = score === null ? 0 : Math.max(0, Math.min(100, score)) / 100;
  const col = score === null ? "#bfc5c9" : score >= 75 ? "#2f6496" : score >= 50 ? "#5a8db5" : "#b5763c";
  return (
    <figure className="inline-flex items-center gap-3" aria-label={`Agreement score ${score ?? "not available"} of 100, ${label}${sources ? `, sources: ${sources.join(", ")}` : ""}`}>
      <svg width={size} height={size} role="img" aria-hidden>
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="#e4e8ea" strokeWidth={6} />
        <circle
          cx={size / 2}
          cy={size / 2}
          r={r}
          fill="none"
          stroke={col}
          strokeWidth={6}
          strokeLinecap="round"
          strokeDasharray={`${c * f} ${c}`}
          transform={`rotate(-90 ${size / 2} ${size / 2})`}
        />
        <text x="50%" y="50%" dominantBaseline="central" textAnchor="middle" fontSize={size * 0.26} fontWeight={600} fill="#424242">
          {score ?? "—"}
        </text>
      </svg>
      <figcaption className="text-[12.5px] leading-tight text-ink">
        <div className="font-semibold capitalize">{label}</div>
        {sources ? <div className="text-ink-faint">{sources.join(" · ")}</div> : null}
      </figcaption>
    </figure>
  );
}
