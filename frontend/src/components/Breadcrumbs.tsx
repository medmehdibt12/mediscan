import { ChevronRight } from "lucide-react";
import { Link, useLocation } from "react-router-dom";

const LABELS: Record<string, string> = {
  scanner: "Scanner", ordonnances: "Mes ordonnances", medicaments: "Mes médicaments", planning: "Mes prises", alertes: "Alertes",
  assistant: "MediSense", produits: "Mes produits", parametres: "Paramètres", analyse: "Comparer des médicaments", "profil-sante": "Profil de santé", laboratoire: "Laboratoire IA",
};

/** Fil d'Ariane : Accueil > section. Les pages de l'application n'ont qu'un niveau, donc le dernier élément est la page courante. */
export function Breadcrumbs() {
  const { pathname } = useLocation();
  const section = pathname.replace(/\/+$/, "").split("/")[2];
  return (
    <nav className="crumbs" aria-label="Fil d’Ariane">
      {section ? (
        <>
          <Link to="/app">Accueil</Link><ChevronRight size={14} aria-hidden="true" />
          <span aria-current="page">{LABELS[section] ?? "Page"}</span>
        </>
      ) : <span aria-current="page">Accueil</span>}
    </nav>
  );
}
