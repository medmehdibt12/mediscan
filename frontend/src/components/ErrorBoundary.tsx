import { AlertTriangle, RefreshCw, RotateCw } from "lucide-react";
import { Component, type ErrorInfo, type ReactNode } from "react";
import { useLocation } from "react-router-dom";

/** Vrai quand l'erreur vient d'un chunk JS introuvable : l'application a été mise à jour pendant que l'onglet restait ouvert. */
export function isChunkError(error: unknown): boolean {
  const m = String((error as { message?: string })?.message ?? error);
  return /dynamically imported module|Importing a module script failed|Loading chunk|Failed to fetch dynamically|error loading dynamically/i.test(m);
}

interface Props { children: ReactNode; resetKey?: string; fullPage?: boolean }
interface State { error: Error | null }

/**
 * Filet de sécurité : sans lui, une erreur de rendu ou un chunk introuvable démonte tout l'arbre React
 * et laisse une page blanche. Ici l'utilisateur voit la cause et peut réessayer sans recharger à la main.
 * Le composant se réinitialise tout seul quand la route change (resetKey).
 */
export class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State { return { error }; }

  componentDidCatch(error: Error, info: ErrorInfo) {
    // Journal console utile au diagnostic ; aucun contenu d'ordonnance n'est affiché ici.
    console.error("[MediScan] erreur d'affichage :", error.message, info.componentStack?.split("\n").slice(0, 3).join(" | "));
  }

  componentDidUpdate(prev: Props) {
    if (this.state.error && prev.resetKey !== this.props.resetKey) this.setState({ error: null });
  }

  render() {
    const { error } = this.state;
    if (!error) return this.props.children;
    const stale = isChunkError(error);
    return (
      <div className={this.props.fullPage ? "auth" : undefined}>
        <div className="state-box err" role="alert">
          <AlertTriangle size={28} />
          <p><strong>{stale ? "Une nouvelle version de MediScan est disponible." : "Cette page n'a pas pu s'afficher."}</strong></p>
          <p className="small muted">
            {stale
              ? "L'application a été mise à jour pendant que cet onglet était ouvert. Rechargez la page pour continuer."
              : "Une erreur inattendue est survenue. Vos données ne sont pas perdues : vous pouvez réessayer."}
          </p>
          <div className="row" style={{ justifyContent: "center", gap: ".5rem" }}>
            {!stale && <button className="btn sm" type="button" onClick={() => this.setState({ error: null })}><RefreshCw size={15} /> Réessayer</button>}
            <button className="btn sm primary" type="button" onClick={() => window.location.reload()}><RotateCw size={15} /> Recharger la page</button>
          </div>
          {!stale && <details className="small faint"><summary>Détail technique</summary>{error.message}</details>}
        </div>
      </div>
    );
  }
}

/** Variante qui se réinitialise à chaque changement d'URL. */
export function RouteBoundary({ children }: { children: ReactNode }) {
  const loc = useLocation();
  return <ErrorBoundary resetKey={loc.pathname}>{children}</ErrorBoundary>;
}
