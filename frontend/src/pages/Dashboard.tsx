import { motion } from "framer-motion";
import { AlertTriangle, Bell, CalendarClock, Pill } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Dropzone, useWindowDrop } from "../components/Dropzone";
import { MediSense } from "../components/MediSense";
import { ErrorState, Loading } from "../components/States";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { accueil } from "../lib/accueil";
import { iso } from "../lib/format";
import { handoff } from "../lib/handoff";
import { useToast } from "../lib/toast";
import type { Analysis, Medication, Schedule } from "../lib/types";

export default function Dashboard() {
  const { user } = useAuth();
  const nav = useNavigate();
  const toast = useToast();
  const [meds, setMeds] = useState<Medication[] | null>(null);
  const [sched, setSched] = useState<Schedule | null>(null);
  const [an, setAn] = useState<Analysis | null>(null);
  const [failed, setFailed] = useState<{ sched?: string; an?: string }>({});

  const load = useCallback(() => {
    setFailed({});
    api.get<Medication[]>("/medications").then(setMeds).catch(() => setMeds([]));
    api.get<Schedule>(`/schedule?view=day&day=${iso(new Date())}`).then(setSched).catch((e: Error) => setFailed((f) => ({ ...f, sched: e.message })));
    api.get<Analysis>("/interactions/analysis").then(setAn).catch((e: Error) => setFailed((f) => ({ ...f, an: e.message })));
  }, []);
  useEffect(() => { load(); }, [load]);

  const go = (f: File) => { handoff.set(f); nav("/app/scanner"); };
  const over = useWindowDrop(go);
  const today = iso(new Date()), salut = accueil();
  const doses = (sched?.days[today] ?? []).slice().sort((a, b) => a.heure.localeCompare(b.heure));
  const nowHM = new Date().toTimeString().slice(0, 5);
  const nextIdx = doses.findIndex((d) => d.heure >= nowHM);
  const active = (meds ?? []).filter((m) => m.active);
  const alerts = an?.alertes ?? [];
  const important = alerts.filter((a) => a.niveau === "danger").length;
  const unverified = active.filter((m) => !m.verifie).length;

  return (
    <div>
      {over && <div className="drop-veil"><div>Relâchez pour analyser l’ordonnance</div></div>}
      <section className="hero-ms">
        <MediSense size={176} accueil pose={failed.sched || failed.an ? "verifier" : "repos"} />
        <div className="grow">
          <h2>{salut.salut}{user?.full_name ? ` ${user.full_name.split(" ")[0]}` : ""}.<br />{salut.message}</h2>
          <p>Je suis MediSense, l’assistante IA de MediScan. Je vous explique votre ordonnance avec des mots simples. Je ne suis pas médecin.</p>
          <div className="row"><Link className="btn aqua" to="/app/scanner">Scanner une ordonnance</Link><Link className="btn nuit" to="/app/assistant">Commencer une conversation</Link></div>
        </div>
      </section>

      <div className="stat-grid">
        {[
          { n: active.length, l: "médicaments actifs", icon: Pill, to: "/app/medicaments" },
          { n: doses.length, l: "prises aujourd’hui", icon: CalendarClock, to: "/app/planning" },
          { n: alerts.length, l: important ? `alertes dont ${important} importante${important > 1 ? "s" : ""}` : "alertes", icon: Bell, to: "/app/alertes" },
        ].map((s, i) => (
          <motion.div key={s.l} initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: i * 0.07 }}>
            <Link to={s.to} className="glass stat" style={{ display: "block", textDecoration: "none", color: "inherit" }}>
              <s.icon size={20} className="muted" /><div className="n grad-text">{meds === null ? "…" : s.n}</div><div className="l">{s.l}</div>
            </Link>
          </motion.div>
        ))}
      </div>

      <Dropzone compact onFile={go} onError={(m) => toast(m, "err")} />

      <p style={{ margin: ".7rem .2rem 0" }}><Link to="/app/ordonnances" className="small">Consulter mes anciennes ordonnances →</Link></p>

      <div className="grid2" style={{ marginTop: "1rem" }}>
        <section className="glass card">
          <h3>Prises du jour</h3>
          {failed.sched ? <ErrorState message={failed.sched} onRetry={load} /> : sched === null ? <Loading rows={2} /> : doses.length === 0 ? (
            <div className="empty"><CalendarClock size={30} /><p>Aucune prise prévue aujourd’hui.</p></div>
          ) : (
            <div className="dose-list">
              {doses.map((d, i) => (
                <div key={`${d.medication_id}${d.heure}`} className={`dose ${i === nextIdx ? "next" : ""}`}>
                  <span className="t">{d.heure}</span><span className="grow"><strong>{d.medicament}</strong>{d.dose && <span className="muted small"> · {d.dose}</span>}</span>
                  {i === nextIdx && <span className="badge ok">Prochaine</span>}
                </div>
              ))}
            </div>
          )}
          {sched && sched.non_planifies.length > 0 && <div className="callout warn" style={{ marginTop: ".8rem" }}><AlertTriangle size={16} /><span className="small">Sans horaire : {sched.non_planifies.map((m) => `${m.medicament} (${m.raison})`).join(" ; ")}.</span></div>}
        </section>

        <section className="glass card">
          <h3>À surveiller</h3>
          {failed.an ? <ErrorState message={failed.an} onRetry={load} /> : an === null ? <Loading rows={2} /> : alerts.length === 0 ? (
            <div className="empty"><Bell size={30} /><p>Aucune alerte documentée.</p><p className="small faint">{an.avis}</p></div>
          ) : alerts.slice(0, 3).map((a, i) => (
            <div key={i} className={`alert-item ${a.niveau === "danger" ? "danger" : a.niveau === "attention" ? "warn" : "info"}`}><AlertTriangle size={18} /><div><strong>{a.medicaments.join(" + ")}</strong><div className="small muted">{a.message}</div></div></div>
          ))}
          {unverified > 0 && <div className="callout warn"><AlertTriangle size={16} /><span className="small">{unverified} produit(s) non vérifié(s) : leurs interactions ne sont pas contrôlées.</span></div>}
          <Link to="/app/alertes" className="small">Tout voir →</Link>
        </section>
      </div>
    </div>
  );
}
