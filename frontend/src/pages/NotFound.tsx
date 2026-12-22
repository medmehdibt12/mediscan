import { Home, Search } from "lucide-react";
import { Link, useLocation } from "react-router-dom";

/** Page 404 : une loupe cherche la page parmi des gélules. Animation CSS seulement, désactivée si « réduire les animations ». */
export function NotFound() {
  const { pathname } = useLocation();
  return (
    <div className="auth">
      <div className="notfound">
        <svg className="nf-art" viewBox="0 0 220 140" role="img" aria-label="Une loupe cherche la page parmi des gélules">
          <g className="nf-pills">
            <g transform="translate(26 92) rotate(-24)"><rect width="46" height="18" rx="9" fill="#e3f4f5" stroke="#0e7c8b" strokeWidth="2" /><rect width="23" height="18" rx="9" fill="#0e7c8b" opacity=".85" /></g>
            <g transform="translate(150 98) rotate(18)"><rect width="46" height="18" rx="9" fill="#e6f1fa" stroke="#0b6bb5" strokeWidth="2" /><rect width="23" height="18" rx="9" fill="#0b6bb5" opacity=".85" /></g>
            <circle cx="104" cy="112" r="9" fill="#e5f4ed" stroke="#2f8f6b" strokeWidth="2" />
          </g>
          <g className="nf-lens">
            <circle cx="96" cy="52" r="30" fill="#fff" fillOpacity=".7" stroke="#0b6bb5" strokeWidth="5" />
            <path d="M118 74l24 24" stroke="#0b6bb5" strokeWidth="9" strokeLinecap="round" />
            <text x="96" y="62" textAnchor="middle" fontSize="28" fontWeight="700" fill="#0b6bb5">?</text>
          </g>
        </svg>
        <h2>Page introuvable</h2>
        <p className="muted">L’adresse <code className="nf-path">{pathname}</code> n’existe pas ou a été déplacée.</p>
        <div className="row" style={{ justifyContent: "center" }}>
          <Link className="btn primary" to="/app"><Home size={17} /> Retour à mon espace</Link>
          <Link className="btn" to="/"><Search size={17} /> Page d’accueil</Link>
        </div>
      </div>
    </div>
  );
}
