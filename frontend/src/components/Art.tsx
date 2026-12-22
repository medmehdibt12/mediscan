/** Illustrations SVG originales (aucun visuel externe). Chaque composant porte ses propres dégradés. */
import { useId } from "react";

interface P { size?: number }

export function Capsule({ size = 120 }: P) {
  const id = useId();
  return (
    <svg width={size} height={size} viewBox="0 0 120 120" aria-hidden="true">
      <defs>
        <linearGradient id={`${id}a`} x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor="#5eead4" /><stop offset="1" stopColor="#0d9488" /></linearGradient>
        <linearGradient id={`${id}b`} x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor="#ffffff" /><stop offset="1" stopColor="#c7d2fe" /></linearGradient>
        <filter id={`${id}s`} x="-30%" y="-30%" width="160%" height="160%"><feDropShadow dx="0" dy="10" stdDeviation="8" floodColor="#000" floodOpacity=".35" /></filter>
      </defs>
      <g transform="rotate(-38 60 60)" filter={`url(#${id}s)`}>
        <path d="M60 26h-16a24 24 0 000 48h16z" fill={`url(#${id}a)`} transform="translate(0 10)" />
        <path d="M60 36h16a24 24 0 010 48H60z" fill={`url(#${id}b)`} />
        <rect x="30" y="42" width="26" height="6" rx="3" fill="#fff" opacity=".35" />
      </g>
    </svg>
  );
}

export function Tablet({ size = 90 }: P) {
  const id = useId();
  return (
    <svg width={size} height={size} viewBox="0 0 100 100" aria-hidden="true">
      <defs>
        <radialGradient id={id} cx=".35" cy=".3" r=".9"><stop offset="0" stopColor="#fbcfe8" /><stop offset="1" stopColor="#ec4899" /></radialGradient>
        <filter id={`${id}s`} x="-30%" y="-30%" width="160%" height="160%"><feDropShadow dx="0" dy="8" stdDeviation="7" floodColor="#000" floodOpacity=".35" /></filter>
      </defs>
      <circle cx="50" cy="50" r="38" fill={`url(#${id})`} filter={`url(#${id}s)`} />
      <path d="M22 50h56" stroke="#9d174d" strokeOpacity=".45" strokeWidth="4" strokeLinecap="round" />
      <ellipse cx="38" cy="32" rx="14" ry="7" fill="#fff" opacity=".35" transform="rotate(-25 38 32)" />
    </svg>
  );
}

export function Bottle({ size = 130 }: P) {
  const id = useId();
  return (
    <svg width={size} height={size} viewBox="0 0 120 140" aria-hidden="true">
      <defs>
        <linearGradient id={id} x1="0" y1="0" x2="1" y2="0"><stop offset="0" stopColor="#fbbf24" /><stop offset=".55" stopColor="#f59e0b" /><stop offset="1" stopColor="#b45309" /></linearGradient>
        <filter id={`${id}s`} x="-30%" y="-20%" width="160%" height="150%"><feDropShadow dx="0" dy="10" stdDeviation="8" floodColor="#000" floodOpacity=".35" /></filter>
      </defs>
      <g filter={`url(#${id}s)`}>
        <rect x="30" y="8" width="60" height="26" rx="8" fill="#e2e8f0" />
        <rect x="24" y="30" width="72" height="100" rx="16" fill={`url(#${id})`} />
        <rect x="32" y="60" width="56" height="44" rx="6" fill="#fff" opacity=".92" />
        <rect x="38" y="68" width="30" height="5" rx="2.5" fill="#0d9488" /><rect x="38" y="79" width="44" height="4" rx="2" fill="#94a3b8" /><rect x="38" y="88" width="36" height="4" rx="2" fill="#94a3b8" />
        <rect x="32" y="40" width="10" height="82" rx="5" fill="#fff" opacity=".25" />
      </g>
    </svg>
  );
}

export function Prescription({ size = 150 }: P) {
  const id = useId();
  return (
    <svg width={size} height={size * 1.25} viewBox="0 0 120 150" aria-hidden="true">
      <defs>
        <linearGradient id={id} x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#ffffff" /><stop offset="1" stopColor="#e2e8f0" /></linearGradient>
        <filter id={`${id}s`} x="-30%" y="-20%" width="160%" height="150%"><feDropShadow dx="0" dy="12" stdDeviation="9" floodColor="#000" floodOpacity=".4" /></filter>
      </defs>
      <g filter={`url(#${id}s)`}>
        <rect x="14" y="8" width="92" height="132" rx="10" fill={`url(#${id})`} />
        <text x="24" y="36" fontFamily="Georgia, serif" fontSize="26" fontStyle="italic" fill="#0d9488" fontWeight="700">Rx</text>
        <rect x="24" y="48" width="70" height="5" rx="2.5" fill="#94a3b8" /><rect x="24" y="60" width="56" height="5" rx="2.5" fill="#cbd5e1" />
        <rect x="22" y="72" width="76" height="14" rx="4" fill="#fde047" opacity=".85" /><rect x="26" y="77" width="62" height="4" rx="2" fill="#475569" />
        <rect x="24" y="94" width="64" height="5" rx="2.5" fill="#cbd5e1" /><rect x="24" y="106" width="48" height="5" rx="2.5" fill="#cbd5e1" />
        <path d="M70 124c8-14 14-2 20-10s8 4 14-6" stroke="#2563eb" strokeWidth="2.5" fill="none" strokeLinecap="round" />
      </g>
    </svg>
  );
}

export function Shield({ size = 110 }: P) {
  const id = useId();
  return (
    <svg width={size} height={size} viewBox="0 0 100 100" aria-hidden="true">
      <defs>
        <linearGradient id={id} x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor="#a78bfa" /><stop offset="1" stopColor="#4f46e5" /></linearGradient>
        <filter id={`${id}s`} x="-30%" y="-30%" width="160%" height="160%"><feDropShadow dx="0" dy="10" stdDeviation="8" floodColor="#000" floodOpacity=".4" /></filter>
      </defs>
      <path d="M50 8l34 12v26c0 22-14 38-34 46C30 84 16 68 16 46V20z" fill={`url(#${id})`} filter={`url(#${id}s)`} />
      <path d="M34 50l11 11 22-24" stroke="#fff" strokeWidth="8" fill="none" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export function CalendarArt({ size = 120 }: P) {
  const id = useId();
  return (
    <svg width={size} height={size} viewBox="0 0 120 120" aria-hidden="true">
      <defs>
        <filter id={id} x="-30%" y="-30%" width="160%" height="160%"><feDropShadow dx="0" dy="10" stdDeviation="8" floodColor="#000" floodOpacity=".4" /></filter>
      </defs>
      <g filter={`url(#${id})`}>
        <rect x="12" y="20" width="96" height="86" rx="14" fill="#f8fafc" />
        <path d="M12 34a14 14 0 0114-14h68a14 14 0 0114 14v10H12z" fill="#2dd4bf" />
        <rect x="32" y="10" width="8" height="20" rx="4" fill="#0f766e" /><rect x="80" y="10" width="8" height="20" rx="4" fill="#0f766e" />
        {[0, 1, 2, 3, 4, 5].map((i) => (
          <circle key={i} cx={30 + (i % 3) * 30} cy={62 + Math.floor(i / 3) * 28} r="7" fill={i === 4 ? "#8b5cf6" : "#cbd5e1"} />
        ))}
      </g>
    </svg>
  );
}

export function Logo({ size = 34 }: P) {
  const id = useId();
  return (
    <svg width={size} height={size} viewBox="0 0 64 64" aria-hidden="true">
      <defs><linearGradient id={id} x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor="#0b6bb5" /><stop offset="1" stopColor="#0e9aa7" /></linearGradient></defs>
      <rect width="64" height="64" rx="16" fill={`url(#${id})`} />
      <g fill="none" stroke="#fff" strokeWidth="4" strokeLinecap="round" strokeLinejoin="round">
        <path d="M14 26h36c0 11-8 18-18 18S14 37 14 26z" /><path d="M32 44v8M23 55h18" /><path d="M44 26c7-1 9-9 4-12-4-2-8 1-6 5" />
      </g>
    </svg>
  );
}
