import { AlertTriangle, RefreshCw } from "lucide-react";
import type { ReactNode } from "react";

/** Erreur de chargement avec possibilité de réessayer : jamais de squelette qui tourne à l'infini. */
export function ErrorState({ message, onRetry }: { message?: string; onRetry?: () => void }) {
  return (
    <div className="state-box err" role="alert">
      <AlertTriangle size={28} />
      <p><strong>Impossible de charger cette partie.</strong></p>
      <p className="small muted">{message || "Le serveur ne répond pas. Vérifiez que le backend est démarré."}</p>
      {onRetry && <button className="btn sm" type="button" onClick={onRetry}><RefreshCw size={15} /> Réessayer</button>}
    </div>
  );
}

export function EmptyState({ icon, title, children }: { icon: ReactNode; title: string; children?: ReactNode }) {
  return <div className="state-box">{icon}<p><strong>{title}</strong></p>{children && <div className="small muted">{children}</div>}</div>;
}

/** Squelette de chargement ; annoncé aux lecteurs d'écran. */
export function Loading({ rows = 3 }: { rows?: number }) {
  return (
    <div role="status" aria-label="Chargement en cours">
      {Array.from({ length: rows }, (_, i) => <div key={i} className="skeleton" style={{ marginBottom: ".6rem", minHeight: 52 }} />)}
    </div>
  );
}
