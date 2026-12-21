import { HeartPulse, ShieldCheck, Trash2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { ErrorState, Loading } from "../components/States";
import { api } from "../lib/api";
import type { Profile } from "../lib/knowledge";

const KINDS = [
  { v: "substance", l: "Substance (ex. pénicilline, aspirine)" },
  { v: "family", l: "Famille (ex. AINS, sulfamides)" },
  { v: "excipient", l: "Excipient (ex. lactose, gluten)" },
  { v: "reaction_history", l: "Réaction passée à un médicament" },
];
const PREG = [{ v: "", l: "Non concernée / ne souhaite pas le préciser" }, { v: "pregnant", l: "Enceinte" }, { v: "breastfeeding", l: "Allaitement" }];

export default function HealthProfile() {
  const [p, setP] = useState<Profile | null>(null);
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");
  const [ok, setOk] = useState(false);
  const [preg, setPreg] = useState("");
  const [kind, setKind] = useState("substance");
  const [label, setLabel] = useState("");
  const [reaction, setReaction] = useState("");
  const [busy, setBusy] = useState(false);
  const [confirmDel, setConfirmDel] = useState(false);

  const load = useCallback(() => { setErr(""); api.get<Profile>("/health-profile").then((x) => { setP(x); setPreg(x.pregnancy_status && x.pregnancy_status !== "none" ? x.pregnancy_status : ""); }).catch((e: Error) => setErr(e.message)); }, []);
  useEffect(() => { load(); }, [load]);

  const act = async (fn: () => Promise<unknown>, done?: string) => {
    setBusy(true); setMsg("");
    try { await fn(); if (done) setMsg(done); load(); } catch (e) { setMsg((e as Error).message); } finally { setBusy(false); }
  };

  if (err) return <ErrorState message={err} onRetry={load} />;
  if (!p) return <Loading rows={3} />;
  return (
    <div>
      <div className="page-head"><h2>Profil de santé</h2><p>Vos allergies servent uniquement à vérifier les médicaments que VOUS analysez. Elles sont privées, jamais partagées, et supprimables à tout moment.</p></div>
      {!p.consent ? (
        <section className="glass card">
          <h3><HeartPulse size={18} aria-hidden /> Activer le profil de santé</h3>
          <p className="small">En activant le profil, vous acceptez que MediScan enregistre les allergies et la situation (grossesse, allaitement) que vous déclarez, uniquement pour contrôler vos médicaments. {p.notice}</p>
          <label className="row small"><input type="checkbox" checked={ok} onChange={(e) => setOk(e.target.checked)} /> J’ai lu et j’accepte l’enregistrement de ces informations de santé.</label>
          <div className="row" style={{ marginTop: ".8rem" }}><button className="btn primary" disabled={!ok || busy} onClick={() => act(() => api.put("/health-profile/consent", { accept: true }), "Profil activé.")}><ShieldCheck size={16} /> Activer</button></div>
        </section>
      ) : (
        <>
          <section className="glass card">
            <h3>Situation</h3>
            <div className="row">
              <select className="input grow" aria-label="Grossesse ou allaitement" value={preg} onChange={(e) => setPreg(e.target.value)}>{PREG.map((o) => <option key={o.v} value={o.v}>{o.l}</option>)}</select>
              <button className="btn" disabled={busy} onClick={() => act(() => api.put("/health-profile/consent", { accept: true, pregnancy_status: preg || "none" }), "Situation enregistrée.")}>Enregistrer</button>
            </div>
            <p className="small muted" style={{ marginTop: ".5rem" }}>MediScan ne dispose pas de contre-indications documentées pour la grossesse : cette information déclenche seulement un rappel de demander conseil à un professionnel.</p>
          </section>
          <section className="glass card">
            <h3>Mes allergies déclarées</h3>
            {p.allergies.length === 0 && <p className="small muted">Aucune allergie déclarée.</p>}
            {p.allergies.map((a) => (
              <div key={a.id} className="row spread" style={{ padding: ".4rem 0", borderBottom: "1px solid var(--border)" }}>
                <div><strong>{a.label}</strong> <span className="badge none">{KINDS.find((k) => k.v === a.kind)?.l.split(" (")[0] ?? a.kind}</span>
                  {a.recognised_as ? <span className="badge info">reconnue : {a.recognised_as.name}</span> : <span className="badge none">non reconnue par la base</span>}
                  {a.reaction && <div className="small muted">Réaction : {a.reaction}</div>}</div>
                <button className="btn sm danger" aria-label={`Supprimer l’allergie ${a.label}`} disabled={busy} onClick={() => act(() => api.del(`/allergies/${a.id}`))}><Trash2 size={14} /></button>
              </div>
            ))}
            {p.legacy_allergies.length > 0 && <p className="small muted" style={{ marginTop: ".5rem" }}>Anciennes allergies saisies à l’inscription : {p.legacy_allergies.join(", ")} (prises en compte, niveau de précision limité).</p>}
            <form className="fields" style={{ marginTop: "1rem" }} onSubmit={(e) => { e.preventDefault(); act(async () => { await api.post("/allergies", { kind, label: label.trim(), reaction: reaction.trim() || undefined }); setLabel(""); setReaction(""); }, "Allergie ajoutée."); }}>
              <select className="input" aria-label="Type d’allergie" value={kind} onChange={(e) => setKind(e.target.value)}>{KINDS.map((k) => <option key={k.v} value={k.v}>{k.l}</option>)}</select>
              <input className="input" aria-label="Nom de l’allergie" required minLength={2} maxLength={160} value={label} onChange={(e) => setLabel(e.target.value)} placeholder="Nom" />
              <input className="input" aria-label="Réaction observée (facultatif)" maxLength={255} value={reaction} onChange={(e) => setReaction(e.target.value)} placeholder="Réaction observée (facultatif)" />
              <button className="btn primary" disabled={busy || label.trim().length < 2}>Ajouter</button>
            </form>
          </section>
          <section className="glass card">
            <h3>Confidentialité</h3>
            <p className="small">{p.notice}</p>
            {!confirmDel ? <button className="btn danger" onClick={() => setConfirmDel(true)}><Trash2 size={15} /> Supprimer mon profil de santé</button> : (
              <div className="callout bad"><div><strong>Supprimer définitivement le profil et toutes les allergies ?</strong><div className="row" style={{ marginTop: ".5rem" }}>
                <button className="btn danger" disabled={busy} onClick={() => act(async () => { await api.del("/health-profile"); setConfirmDel(false); }, "Profil supprimé.")}>Oui, tout supprimer</button><button className="btn ghost" onClick={() => setConfirmDel(false)}>Annuler</button></div></div></div>
            )}
          </section>
        </>
      )}
      {msg && <p role="status" className="small" style={{ marginTop: ".8rem" }}>{msg}</p>}
      <p className="small muted" style={{ marginTop: "1rem" }}>{p.emergency}</p>
    </div>
  );
}
