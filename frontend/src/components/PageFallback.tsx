import { Hygieia } from "./Medical";

/** Indicateur affiché pendant le chargement d'une page : discret, dans la zone de contenu uniquement. */
export function PageFallback() {
  return (
    <div className="page-loading" role="status" aria-label="Chargement de la page">
      <span className="load-bowl"><Hygieia size={44} color="var(--primary)" /></span>
    </div>
  );
}
