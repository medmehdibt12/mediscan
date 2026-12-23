import { ArrowLeft, Check, CircleDashed, Pencil, Trash2, X } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ErrorState, Loading } from "../components/States";
import { api } from "../lib/api";
import { useConfirmer } from "../lib/confirmer";
import { motsSimples } from "../lib/mots";
import { dateLongue, heure } from "../lib/ordonnances";
import { FIELD_KEYS, FIELD_LABEL } from "../lib/scanValidation";
import type { Scan, ScanItem } from "../lib/types";

const ETAT: Record<ScanItem["status"], { ton: string; texte: string; icone: JSX.Element }> = {
  confirmed: { ton: "ok", texte: "Confirmé par vous", icone: <Check size={12} /> },
  rejected: { ton: "none", texte: "Écarté par vous", icone: <X size={12} /> },
  corrected: { ton: "warn", texte: "Corrigé, pas encore confirmé", icone: <Pencil size={12} /> },
  pending: { ton: "warn", texte: "Pas encore vérifié", icone: <CircleDashed size={12} /> },
};

/** Détail d'une ordonnance : pour chaque ligne, ce qui a été retenu, ce que vous avez corrigé et ce qui reste à vérifier. */
export default function Ordonnance() {
  const { id } = useParams();
  const nav = useNavigate();
  const confirmer = useConfirmer();
  const [scan, setScan] = useState<Scan | null>(null);
  const [erreur, setErreur] = useState("");
  const charger = useCallback(() => {
    setErreur(""); setScan(null);
    if (!/^\d+$/.test(id ?? "")) { setErreur("Cette ordonnance n’existe pas."); return; }
    api.get<Scan>(`/scans/${id}`).then(setScan).catch((e: Error) => setErreur(/introuvable/i.test(e.message) ? "Cette ordonnance n’existe plus." : e.message));
  }, [id]);
  useEffect(charger, [charger]);

  const retour = <Link className="btn sm ghost" to="/app/ordonnances"><ArrowLeft size={16} /> Toutes mes ordonnances</Link>;
  if (erreur) return <div>{retour}<ErrorState message={erreur} onRetry={charger} /></div>;
  if (!scan) return <div>{retour}<Loading /></div>;

  const reste = scan.status === "confirmed" ? 0 : scan.items.filter((i) => i.status === "pending" || i.status === "corrected").length;
  const traitement = scan.traitement ?? [];
  const supprimer = () => confirmer({
    titre: "Supprimer cette ordonnance de l’historique ?", cible: `Ordonnance du ${dateLongue(scan.created_at)}`,
    detail: "Les médicaments que vous avez déjà confirmés restent dans votre liste.",
    confirmer: "Confirmer la suppression", action: async () => { await api.del(`/scans/${scan.id}`); nav("/app/ordonnances", { replace: true }); }, succes: "Ordonnance supprimée.",
  });
  return (
    <div>
      {retour}
      <div className="page-head row spread" style={{ marginTop: ".6rem" }}>
        <div><h2>Ordonnance du {dateLongue(scan.created_at)}</h2><p>Lue à {heure(scan.created_at)}{scan.page_count > 1 && ` · ${scan.page_count} pages`}. La photo n’a pas été gardée : comparez toujours avec votre feuille.</p></div>
        <button className="btn danger" type="button" onClick={() => void supprimer()}><Trash2 size={16} /> Supprimer</button>
      </div>

      {reste > 0 && (
        <div className="callout warn ordo-attente">
          <CircleDashed size={18} /><span className="grow">{reste > 1 ? `${reste} médicaments attendent votre vérification. Ils ne sont pas` : "Un médicament attend votre vérification. Il n’est pas"} dans votre liste.</span>
          <Link className="btn sm primary" to={`/app/scanner?scan=${scan.id}`}>Reprendre la vérification</Link>
        </div>
      )}
      {scan.items.length === 0 && <div className="glass card empty"><p>Aucun médicament n’a pu être lu sur cette ordonnance.</p><Link className="btn" to="/app/scanner">Réessayer avec une autre photo</Link></div>}

      <ul className="ordo-liste">
        {scan.items.map((it) => {
          const e = ETAT[it.status], corr = it.corrections ?? {}, sur = it.status === "confirmed";
          return (
            <li key={it.id} className={`glass ordo ordo-ligne ${it.status === "rejected" ? "off" : ""}`}>
              <div className="row spread">
                <strong className="ordo-nom">{it.effective.drug_name ?? "Nom non reconnu"}</strong>
                <span className={`badge ${e.ton}`}>{e.icone}{e.texte}</span>
              </div>
              {it.nom_lu && <div className="small muted">Lu sur la feuille : « {it.nom_lu} »</div>}
              <dl className="ordo-champs">
                {FIELD_KEYS.map((k) => (
                  <div key={k}><dt>{FIELD_LABEL[k]}</dt><dd>{it.effective[k] || <span className="faint">non indiqué</span>}{it.effective[k] && !sur && !(k in corr) && it.status !== "rejected" && <span className="small muted"> (à vérifier)</span>}{k in corr && <span className="small muted"> (choisi par vous)</span>}</dd></div>
                ))}
              </dl>
              {!sur && it.status !== "rejected" && it.note && <p className="small muted" style={{ margin: 0 }}>{motsSimples(it.note).replace(", puis touchez la bonne valeur", "")}</p>}
            </li>
          );
        })}
      </ul>

      {traitement.length > 0 && (
        <section className="glass card" style={{ marginTop: "1rem" }}>
          <h3>Dans votre liste aujourd’hui</h3>
          <div className="reads">{traitement.map((m) => <span key={m.id} className={`badge ${m.active ? "info" : "none"}`}>{m.drug_name}{!m.active && " · arrêté"}</span>)}</div>
          <p className="small muted" style={{ margin: ".6rem 0 0" }}>Vous avez peut-être modifié la dose ou les horaires depuis. <Link to="/app/medicaments">Voir mes médicaments</Link></p>
        </section>
      )}
    </div>
  );
}
