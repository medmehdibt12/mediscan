import { AlertTriangle, CalendarX, ChevronLeft, ChevronRight } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../lib/api";
import { addDays, dayLabel, iso, monthLabel, parseISO } from "../lib/format";
import type { Schedule, TimelineRow } from "../lib/types";

type View = "day" | "week" | "month";
const STATE: Record<string, string> = { "en cours": "En cours", "terminé": "Terminé", "à venir": "À venir", "durée inconnue": "Durée non précisée", "arrêté": "Arrêté" };

export default function Planning() {
  const [view, setView] = useState<View>("week");
  const [anchor, setAnchor] = useState(() => new Date());
  const [data, setData] = useState<Schedule | null>(null);
  const [tl, setTl] = useState<TimelineRow[] | null>(null);
  const [err, setErr] = useState("");

  useEffect(() => {
    setData(null); setErr("");
    api.get<Schedule>(`/schedule?view=${view}&day=${iso(anchor)}`).then(setData).catch((e) => setErr(e.message));
  }, [view, anchor]);
  useEffect(() => { api.get<TimelineRow[]>("/schedule/timeline").then(setTl).catch(() => setTl([])); }, []);

  const step = (dir: number) => setAnchor((a) => (view === "month" ? new Date(a.getFullYear(), a.getMonth() + dir, 1) : addDays(a, dir * (view === "week" ? 7 : 1))));
  const today = iso(new Date());
  const days = data ? Object.keys(data.days).sort() : [];
  const title = !data ? "…" : view === "month" ? monthLabel(anchor) : view === "day" ? dayLabel(data.from) : `${dayLabel(data.from)} → ${dayLabel(data.to)}`;

  return (
    <div>
      <div className="page-head"><h2>Planning des prises</h2><p>Calculé à partir de la fréquence de chaque médicament et de vos heures de lever et de coucher (réglables dans les paramètres).</p></div>
      <div className="row spread" style={{ marginBottom: "1rem" }}>
        <div className="tabs" role="tablist">{(["day", "week", "month"] as View[]).map((v) => <button key={v} role="tab" aria-selected={view === v} onClick={() => setView(v)}>{v === "day" ? "Jour" : v === "week" ? "Semaine" : "Mois"}</button>)}</div>
        <div className="row"><button className="btn sm" aria-label="Précédent" onClick={() => step(-1)}><ChevronLeft size={16} /></button><strong style={{ minWidth: 160, textAlign: "center" }}>{title}</strong><button className="btn sm" aria-label="Suivant" onClick={() => step(1)}><ChevronRight size={16} /></button><button className="btn sm ghost" onClick={() => setAnchor(new Date())}>Aujourd’hui</button></div>
      </div>
      {err && <div className="callout bad">{err}</div>}
      {!data && !err && <div className="skeleton" />}
      {data && data.non_planifies.length > 0 && (
        <div className="callout warn" style={{ marginBottom: "1rem" }}><AlertTriangle size={18} /><div><strong>Sans horaire calculable</strong>{data.non_planifies.map((n) => <div key={n.medicament} className="small">{n.medicament} : {n.raison}</div>)}</div></div>
      )}
      {data && data.total === 0 && <div className="glass card empty"><CalendarX size={34} /><p>Aucune prise sur cette période.</p></div>}
      {data && days.filter((d) => data.days[d].length > 0).map((d) => (
        <div key={d} className={`glass day ${d === today ? "today" : ""}`}>
          <h4>{dayLabel(d)}{d === today && <span className="badge ok" style={{ marginLeft: ".5rem" }}>Aujourd’hui</span>}</h4>
          <div className="dose-list">{data.days[d].slice().sort((a, b) => a.heure.localeCompare(b.heure)).map((e, i) => (
            <div className="dose" key={i}><span className="t">{e.heure}</span><span className="grow"><strong>{e.medicament}</strong>{e.dose && <span className="muted small"> · {e.dose}</span>}</span></div>))}</div>
        </div>
      ))}

      {tl && tl.length > 0 && (
        <section className="glass card" style={{ marginTop: "1.4rem" }}>
          <h3>Durée des traitements</h3>
          <div className="tl">{tl.map((r) => {
            const total = r.end ? Math.max(1, (parseISO(r.end).getTime() - parseISO(r.start).getTime()) / 864e5) : 0;
            const left = r.days_left ?? 0;
            const pct = r.end ? Math.min(100, Math.max(0, ((total - left) / total) * 100)) : 0;
            return (
              <div className="bar" key={r.medication_id}>
                <strong className="ellipsis">{r.medicament}</strong>
                {r.end ? <div className="progress" aria-label={`${Math.round(pct)} % écoulé`}><i style={{ width: `${pct}%` }} /></div> : <span className="small faint">Pas de date de fin</span>}
                <span className="small muted">{STATE[r.state] ?? r.state}{r.end && r.state === "en cours" ? ` · ${left} j` : ""}</span>
              </div>);
          })}</div>
        </section>
      )}
    </div>
  );
}
