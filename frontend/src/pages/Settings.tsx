import { Trash2 } from "lucide-react";
import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { DownloadButton } from "../components/DownloadButton";
import { api, token } from "../lib/api";
import { useAuth } from "../lib/auth";
import { useToast } from "../lib/toast";

export default function SettingsPage() {
  const { user, refresh, logout } = useAuth();
  const toast = useToast();
  const nav = useNavigate();
  const [f, setF] = useState(() => ({
    full_name: user?.full_name ?? "", wake: user?.wake ?? "07:00", bed: user?.bed ?? "22:00", notify_enabled: user?.notify_enabled ?? true,
    notify_lead_min: user?.notify_lead_min ?? 10, allergies: (user?.allergies ?? []).join(", "),
  }));
  const [busy, setBusy] = useState(false);
  const [confirmDel, setConfirmDel] = useState(false);

  async function save(e: FormEvent) {
    e.preventDefault(); setBusy(true);
    try {
      await api.patch("/auth/me", { ...f, full_name: f.full_name.trim() || null, notify_lead_min: Number(f.notify_lead_min), allergies: f.allergies.split(",").map((s) => s.trim()).filter(Boolean) });
      await refresh(); toast("Paramètres enregistrés.", "ok");
    } catch (x) { toast(x instanceof Error ? x.message : "Erreur", "err"); } finally { setBusy(false); }
  }
  async function exportData(): Promise<boolean> {
    try {
      const res = await fetch("/auth/me/export", { headers: { Authorization: `Bearer ${token.get() ?? ""}` } });
      if (!res.ok) throw new Error("Export impossible.");
      const url = URL.createObjectURL(await res.blob());
      const a = document.createElement("a"); a.href = url; a.download = "mediscan-mes-donnees.json"; a.click(); URL.revokeObjectURL(url);
      return true;
    } catch (x) { toast(x instanceof Error ? x.message : "Erreur", "err"); return false; }
  }
  async function deleteAccount() {
    try { await api.del("/auth/me"); logout(); nav("/"); } catch (x) { toast(x instanceof Error ? x.message : "Erreur", "err"); }
  }

  return (
    <div>
      <div className="page-head"><h2>Paramètres</h2><p>Vos horaires servent à placer les prises dans la journée.</p></div>
      <form className="glass card" onSubmit={save}>
        <label className="field">Nom<input className="input" value={f.full_name} maxLength={80} onChange={(e) => setF({ ...f, full_name: e.target.value })} /></label>
        <div className="grid2">
          <label className="field">Heure de lever<input className="input" type="time" required value={f.wake} onChange={(e) => setF({ ...f, wake: e.target.value })} /></label>
          <label className="field">Heure de coucher<input className="input" type="time" required value={f.bed} onChange={(e) => setF({ ...f, bed: e.target.value })} /></label>
        </div>
        <label className="field">Allergies connues (séparées par des virgules)<input className="input" value={f.allergies} onChange={(e) => setF({ ...f, allergies: e.target.value })} placeholder="ex. pénicilline, aspirine" /></label>
        <div className="grid2">
          <label className="checkline" style={{ alignItems: "center" }}><input type="checkbox" checked={f.notify_enabled} onChange={(e) => setF({ ...f, notify_enabled: e.target.checked })} /><span>Rappels de prise activés</span></label>
          <label className="field" style={{ margin: 0 }}>Rappel avant la prise (minutes)<input className="input" type="number" min={0} max={180} value={f.notify_lead_min} onChange={(e) => setF({ ...f, notify_lead_min: Number(e.target.value) })} /></label>
        </div>
        <button className="btn primary" disabled={busy}>{busy ? <span className="spinner" /> : "Enregistrer"}</button>
      </form>
      <section className="glass card">
        <h3>Vos données</h3>
        <p className="small muted">Exportez tout ce que MediScan conserve à votre sujet, ou supprimez définitivement votre compte.</p>
        <div className="row"><DownloadButton label="Exporter mes données" onDownload={exportData} />
          {!confirmDel ? <button className="btn danger" type="button" onClick={() => setConfirmDel(true)}><Trash2 size={16} /> Supprimer mon compte</button>
            : <><span className="small">Action définitive : médicaments, scans, conversations et produits seront effacés.</span><button className="btn danger" type="button" onClick={() => void deleteAccount()}>Oui, tout supprimer</button><button className="btn ghost" type="button" onClick={() => setConfirmDel(false)}>Annuler</button></>}
        </div>
      </section>
    </div>
  );
}
