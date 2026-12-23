import { motion } from "framer-motion";
import { Pencil, Pill, Power, ScanLine, Trash2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../lib/api";
import { useConfirmer } from "../lib/confirmer";
import { useToast } from "../lib/toast";
import type { Medication } from "../lib/types";

export default function Medications() {
  const toast = useToast();
  const confirmer = useConfirmer();
  const [list, setList] = useState<Medication[] | null>(null);
  const [editing, setEditing] = useState<number | null>(null);
  const [form, setForm] = useState({ dose: "", frequence: "", duree: "" });
  const load = useCallback(() => { api.get<Medication[]>("/medications").then(setList).catch((e) => { toast(e.message, "err"); setList([]); }); }, [toast]);
  useEffect(load, [load]);

  const patch = async (id: number, body: Record<string, unknown>, ok: string) => {
    try { await api.patch(`/medications/${id}`, body); toast(ok, "ok"); load(); setEditing(null); } catch (e) { toast(e instanceof Error ? e.message : "Erreur", "err"); }
  };
  const remove = (m: Medication) => confirmer({
    titre: "Supprimer ce médicament de votre liste ?", cible: m.drug_name,
    detail: "Ses prises et ses alertes disparaîtront aussi. Votre ordonnance n’est pas modifiée : ne changez pas votre traitement sans l’avis d’un professionnel.",
    confirmer: "Confirmer la suppression", action: async () => { await api.del(`/medications/${m.id}`); load(); }, succes: "Médicament supprimé.",
  });
  const basculer = async (m: Medication) => {
    if (m.active && !(await confirmer({
      titre: "Marquer ce traitement comme arrêté ?", cible: m.drug_name, ton: "question", confirmer: "Oui, il est arrêté",
      detail: "À utiliser si votre traitement est terminé ou si votre médecin l’a arrêté. MediScan ne conseille jamais d’arrêter un traitement.",
    }))) return;
    void patch(m.id, { active: !m.active }, m.active ? "Traitement marqué comme arrêté." : "Traitement repris.");
  };

  return (
    <div>
      <div className="page-head row spread"><div><h2>Mes médicaments</h2><p>Votre liste, issue de vos confirmations. Modifiez la dose, la fréquence ou la durée ; le planning se recalcule.</p></div><Link className="btn primary" to="/app/scanner"><ScanLine size={17} /> Scanner</Link></div>
      {list === null && <div className="skeleton" />}
      {list?.length === 0 && <div className="glass card empty"><Pill size={36} /><p>Aucun médicament pour l’instant.</p><Link className="btn primary" to="/app/scanner">Scanner une ordonnance</Link></div>}
      {list?.map((m, i) => (
        <motion.div key={m.id} className={`glass med ${m.active ? "" : "off"}`} initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: i * 0.04 }} layout>
          <div>
            <div className="row"><strong style={{ fontSize: "1.1rem" }}>{m.drug_name}</strong>{!m.verifie && (m.controle === "substance" ? <span className="badge info">Interactions contrôlées par substance</span> : m.controle === "partiel" ? <span className="badge user">Contrôle partiel</span> : <span className="badge user">Non vérifié</span>)}{!m.active && <span className="badge none">Arrêté</span>}</div>
            {!m.verifie && (m.substances?.length ?? 0) > 0 && <div className="small muted">Substances contrôlées : {m.substances!.join(", ")}</div>}
            <div className="meta">{m.dose && <span className="badge info">{m.dose}</span>}{m.frequence && <span className="badge info">{m.frequence}</span>}{m.duree && <span className="badge info">{m.duree}</span>}
              {!m.dose && !m.frequence && !m.duree && <span className="small faint">Posologie non renseignée</span>}</div>
          </div>
          <div className="row">
            <button className="btn sm" type="button" aria-label={`Modifier ${m.drug_name}`} onClick={() => { setEditing(editing === m.id ? null : m.id); setForm({ dose: m.dose ?? "", frequence: m.frequence ?? "", duree: m.duree ?? "" }); }}><Pencil size={15} /></button>
            <button className="btn sm" type="button" aria-label={m.active ? "Arrêter" : "Reprendre"} title={m.active ? "Marquer comme arrêté" : "Reprendre"} onClick={() => void basculer(m)}><Power size={15} /></button>
            <button className="btn sm danger" type="button" aria-label={`Supprimer ${m.drug_name}`} onClick={() => void remove(m)}><Trash2 size={15} /></button>
          </div>
          {editing === m.id && (
            <form className="edit-grid" onSubmit={(e) => { e.preventDefault(); void patch(m.id, form, "Modifications enregistrées."); }}>
              {(["dose", "frequence", "duree"] as const).map((k) => (
                <label key={k} className="field" style={{ margin: 0 }}>{k === "dose" ? "Dose" : k === "frequence" ? "Fréquence" : "Durée"}
                  <input className="input" value={form[k]} maxLength={60} onChange={(e) => setForm({ ...form, [k]: e.target.value })} /></label>
              ))}
              <div className="row" style={{ alignItems: "flex-end" }}><button className="btn primary" type="submit">Enregistrer</button><button className="btn ghost" type="button" onClick={() => setEditing(null)}>Annuler</button></div>
            </form>
          )}
        </motion.div>
      ))}
    </div>
  );
}
