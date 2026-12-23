/** Éléments d'identité pharmaceutique, tous dessinés pour MediScan (aucune ressource externe) et volontairement sobres. */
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
