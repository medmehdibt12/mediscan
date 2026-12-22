/** Éléments d'identité pharmaceutique, tous dessinés pour MediScan (aucune ressource externe) et volontairement sobres. */
import { useId } from "react";

/** Coupe d'Hygie : symbole des pharmaciens (coupe et serpent). */
export function Hygieia({ size = 40, color = "currentColor" }: { size?: number; color?: string }) {
  return (
    <svg width={size} height={size} viewBox="0 0 64 64" fill="none" stroke={color} strokeWidth="3.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M13 26h38c0 11-8.5 18-19 18S13 37 13 26z" />
      <path d="M32 44v9M22 56h20" />
      <path d="M45 26c7-1 10-9 4-13-5-3-9 1-7 5" />
      <circle cx="49.5" cy="13.5" r="1.1" fill={color} stroke="none" />
      <path d="M32 44c-5-1.5-5-5 0-6.2" opacity=".0" />
    </svg>
  );
}

/** Molécule stylisée (atomes reliés) : motif de fond très discret. */
export function Molecule({ size = 140, className = "" }: { size?: number; className?: string }) {
  return (
    <svg className={className} width={size} height={size} viewBox="0 0 140 140" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
      <path d="M30 96l22-30 36 6 22-34M52 66L40 36M88 72l10 36M30 96l24 22" />
      <circle cx="30" cy="96" r="9" /><circle cx="52" cy="66" r="6" fill="currentColor" stroke="none" /><circle cx="88" cy="72" r="9" />
      <circle cx="110" cy="38" r="6" fill="currentColor" stroke="none" /><circle cx="40" cy="36" r="5" /><circle cx="98" cy="108" r="5" fill="currentColor" stroke="none" /><circle cx="54" cy="118" r="5" />
    </svg>
  );
}

/** Hexagone de benzène : deuxième motif de laboratoire. */
export function Benzene({ size = 120, className = "" }: { size?: number; className?: string }) {
  return (
    <svg className={className} width={size} height={size} viewBox="0 0 120 120" fill="none" stroke="currentColor" strokeWidth="2" strokeLinejoin="round" aria-hidden="true">
      <path d="M60 14l39 22.5v45L60 104 21 81.5v-45z" /><path d="M60 30l25 14.5v29L60 88 35 73.5v-29z" opacity=".6" />
    </svg>
  );
}

/** Gélule inclinée, utilisée comme poignée de cordelette ou petite pastille d'accent. */
export function MiniCapsule({ width = 16, height = 30 }: { width?: number; height?: number }) {
  const id = useId();
  return (
    <svg width={width} height={height} viewBox="0 0 16 30" aria-hidden="true">
      <defs><clipPath id={id}><rect x="1" y="1" width="14" height="28" rx="7" /></clipPath></defs>
      <g clipPath={`url(#${id})`}><rect width="16" height="15" fill="#0b6bb5" /><rect y="15" width="16" height="15" fill="#e8f3fa" /></g>
      <rect x="1" y="1" width="14" height="28" rx="7" fill="none" stroke="#0b6bb5" strokeWidth="1.4" />
      <rect x="4" y="4" width="2.2" height="9" rx="1.1" fill="#fff" opacity=".55" />
    </svg>
  );
}
