import { FileText, ScanLine, Search, Trash2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { EmptyState, ErrorState, Loading } from "../components/States";
import { api } from "../lib/api";
import { useConfirmer } from "../lib/confirmer";
import { dateLongue, etat, filtrer, heure } from "../lib/ordonnances";
import type { Resume } from "../lib/types";

/** Historique : une carte par ordonnance lue, de la plus récente à la plus ancienne. */
export default function Ordonnances() {
  const confirmer = useConfirmer();
  const [liste, setListe] = useState<Resume[] | null>(null);
  const [erreur, setErreur] = useState("");
  const [q, setQ] = useState("");
  const [seul, setSeul] = useState(false);
  const charger = useCallback(() => {
    setErreur("");
    api.get<Resume[]>("/scans").then(setListe).catch((e: Error) => setErreur(e.message));
  }, []);
  useEffect(charger, [charger]);

  const supprimer = (o: Resume) => confirmer({
    titre: "Supprimer cette ordonnance de l’historique ?", cible: `Ordonnance du ${dateLongue(o.created_at)}`,
    detail: "Les médicaments que vous avez déjà confirmés restent dans votre liste.",
    confirmer: "Confirmer la suppression", action: async () => { await api.del(`/scans/${o.id}`); charger(); }, succes: "Ordonnance supprimée.",
  });

  const vues = filtrer(liste ?? [], q, seul);
  const attente = (liste ?? []).filter((o) => etat(o).aVerifier).length;
  return (
    <div>
      <div className="page-head row spread">
        <div><h2>Mes ordonnances</h2><p>Retrouvez ce que MediScan a lu sur vos ordonnances. La photo n’est jamais gardée : conservez votre feuille.</p></div>
        <Link className="btn primary" to="/app/scanner"><ScanLine size={17} /> Scanner une ordonnance</Link>
      </div>

      {erreur ? <ErrorState message={erreur} onRetry={charger} /> : liste === null ? <Loading /> : liste.length === 0 ? (
        <div className="glass card"><EmptyState icon={<FileText size={36} />} title="Aucune ordonnance pour l’instant.">Scannez votre première ordonnance : elle apparaîtra ici.</EmptyState></div>
      ) : (
        <>
          <div className="row ordo-outils">
            <label className="ordo-cherche"><Search size={17} aria-hidden="true" /><input className="input" type="search" placeholder="Chercher un médicament" aria-label="Chercher une ordonnance par nom de médicament" value={q} maxLength={60} onChange={(e) => setQ(e.target.value)} /></label>
            {attente > 0 && <button type="button" className={`chip ${seul ? "on" : ""}`} aria-pressed={seul} onClick={() => setSeul(!seul)}>À vérifier ({attente})</button>}
          </div>
          {vues.length === 0 && <div className="glass card"><EmptyState icon={<Search size={32} />} title="Aucune ordonnance ne correspond.">Essayez un autre nom, ou <button type="button" className="lien" onClick={() => { setQ(""); setSeul(false); }}>affichez toutes vos ordonnances</button>.</EmptyState></div>}
          <ul className="ordo-liste">
            {vues.map((o) => {
              const e = etat(o); const reste = o.medicaments.length - 4;
              return (
                <li key={o.id} className="glass ordo">
                  <div className="ordo-tete">
                    <Link className="ordo-titre" to={`/app/ordonnances/${o.id}`}>Ordonnance du {dateLongue(o.created_at)}</Link>
                    <span className="small muted">Lue à {heure(o.created_at)}{o.page_count > 1 && ` · ${o.page_count} pages`}</span>
                  </div>
                  <span className={`badge ${e.ton}`}>{e.texte}</span>
                  {o.medicaments.length > 0 && (
                    <div className="reads ordo-noms">
                      {o.medicaments.slice(0, 4).map((m, i) => <span key={i} className={`badge ${m.confirme ? "info" : "none"}`}>{m.nom}{!m.confirme && " · non confirmé"}</span>)}
                      {reste > 0 && <span className="small muted">et {reste} autre{reste > 1 ? "s" : ""}</span>}
                    </div>
                  )}
                  <div className="row ordo-actions">
                    {e.aVerifier && <Link className="btn sm primary" to={`/app/scanner?scan=${o.id}`}>Reprendre la vérification</Link>}
                    <Link className="btn sm" to={`/app/ordonnances/${o.id}`}>Voir le détail</Link>
                    <button className="btn sm danger" type="button" aria-label={`Supprimer l’ordonnance du ${dateLongue(o.created_at)}`} onClick={() => void supprimer(o)}><Trash2 size={15} /></button>
                  </div>
                </li>
              );
            })}
          </ul>
        </>
      )}
    </div>
  );
}
