/** Bouclier à serrure pour la connexion : l'anse s'ouvre quand le formulaire est complet, le bouclier tremble en cas d'erreur. */
export function AuthArt({ ready, error, busy }: { ready: boolean; error: boolean; busy: boolean }) {
  return (
    <svg className={`auth-art ${ready ? "ready" : ""} ${error ? "shake" : ""} ${busy ? "busy" : ""}`} viewBox="0 0 120 130" role="img" aria-label={ready ? "Formulaire complet" : "Connexion sécurisée"}>
      <path d="M60 8l44 16v34c0 30-19 52-44 64C35 110 16 88 16 58V24z" fill="#e6f1fa" stroke="#0b6bb5" strokeWidth="4" strokeLinejoin="round" />
      <g className="aa-lock">
        <path className="aa-shackle" d="M47 62V52a13 13 0 0126 0v10" fill="none" stroke="#0b6bb5" strokeWidth="6" strokeLinecap="round" />
        <rect x="40" y="60" width="40" height="30" rx="7" fill="#0b6bb5" />
        <circle cx="60" cy="73" r="4.5" fill="#fff" /><rect x="58" y="75" width="4" height="9" rx="2" fill="#fff" />
      </g>
    </svg>
  );
}
