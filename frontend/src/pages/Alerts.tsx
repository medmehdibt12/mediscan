import { AlertTriangle, Info, ShieldAlert, ShieldCheck } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ErrorState, Loading } from "../components/States";
import { api } from "../lib/api";
import { LEVEL_LABEL, TYPE_LABEL } from "../lib/format";
import type { Analysis, Graph } from "../lib/types";

const COLOR: Record<string, string> = { danger: "#fb7185", attention: "#fbbf24", info: "#60a5fa" };

function InteractionGraph({ g }: { g: Graph }) {
  const W = 640, H = 420;
  const init = useMemo(() => {
    const n = g.nodes.length;
    return Object.fromEntries(g.nodes.map((nd, i) => [nd.id, { x: W / 2 + Math.cos((2 * Math.PI * i) / n - Math.PI / 2) * (n > 1 ? 160 : 0), y: H / 2 + Math.sin((2 * Math.PI * i) / n - Math.PI / 2) * (n > 1 ? 150 : 0) }]));
  }, [g]);
  const [pos, setPos] = useState(init);
  const drag = useRef<string | null>(null);
  const svg = useRef<SVGSVGElement>(null);
  useEffect(() => setPos(init), [init]);

  const move = (e: React.PointerEvent) => {
    if (!drag.current || !svg.current) return;
    const r = svg.current.getBoundingClientRect();
    const x = Math.min(W - 30, Math.max(30, ((e.clientX - r.left) / r.width) * W));
    const y = Math.min(H - 20, Math.max(20, ((e.clientY - r.top) / r.height) * H));
    setPos((p) => ({ ...p, [drag.current!]: { x, y } }));
  };
  return (
    <svg ref={svg} className="graph" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Graphe des interactions entre vos médicaments : la liste équivalente est affichée en dessous." onPointerMove={move} onPointerUp={() => { drag.current = null; }} onPointerLeave={() => { drag.current = null; }}>
      {g.edges.map((e) => pos[e.source] && pos[e.target] && (
        <line key={e.id} x1={pos[e.source].x} y1={pos[e.source].y} x2={pos[e.target].x} y2={pos[e.target].y} stroke={COLOR[e.level] ?? "#94a3b8"} strokeWidth={e.level === "danger" ? 4 : 2.5} strokeLinecap="round" opacity=".85" />
      ))}
      {g.nodes.map((n) => pos[n.id] && (
        <g key={n.id} className="node" transform={`translate(${pos[n.id].x} ${pos[n.id].y})`} onPointerDown={(e) => { drag.current = n.id; (e.target as Element).setPointerCapture?.(e.pointerId); }} style={{ touchAction: "none" }}>
          <circle r="22" fill={n.mine ? "url(#gn)" : "rgba(148,163,184,.35)"} stroke={n.has_documented_data ? "#2dd4bf" : "#64748b"} strokeWidth="2" strokeDasharray={n.has_documented_data ? "0" : "4 3"} />
          <text y="38" textAnchor="middle">{n.label.length > 18 ? `${n.label.slice(0, 17)}…` : n.label}</text>
        </g>
      ))}
      <defs><linearGradient id="gn" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor="#2dd4bf" /><stop offset="1" stopColor="#8b5cf6" /></linearGradient></defs>
    </svg>
  );
}

export default function Alerts() {
  const [an, setAn] = useState<Analysis | null>(null);
  const [g, setG] = useState<Graph | null>(null);
  const [scope, setScope] = useState<"mine" | "all">("mine");
  const [err, setErr] = useState("");
  const [gErr, setGErr] = useState("");
  const loadGraph = useCallback(() => { setG(null); setGErr(""); api.get<Graph>(`/interactions/graph?scope=${scope}`).then(setG).catch((e: Error) => setGErr(e.message)); }, [scope]);
  useEffect(() => { api.get<Analysis>("/interactions/analysis").then(setAn).catch((e) => setErr(e.message)); }, []);
  useEffect(() => { loadGraph(); }, [loadGraph]);

  const top = an?.niveau_max;
  return (
    <div>
      <div className="page-head"><h2>Alertes et interactions</h2><p>Basées uniquement sur les données documentées de la base. Une absence d’alerte ne prouve pas l’absence de risque.</p></div>
      {err && <ErrorState message={err} onRetry={() => { setErr(""); api.get<Analysis>("/interactions/analysis").then(setAn).catch((e) => setErr(e.message)); }} />}
      {!an && !err && <Loading rows={2} />}
      {an && (
        <>
          <div className={`callout ${top === "danger" ? "bad" : an.alertes.length ? "warn" : "ok"}`} style={{ marginBottom: "1rem" }}>
            {an.alertes.length ? <ShieldAlert size={20} /> : <ShieldCheck size={20} />}
            <div><strong>{an.alertes.length ? `${an.alertes.length} point${an.alertes.length > 1 ? "s" : ""} à regarder avec un pharmacien` : "Aucune alerte documentée"}</strong>
              <div className="small muted">{an.medicaments_analyses.length} médicament(s) analysé(s). {an.avis}</div></div>
          </div>
          {(an.produits_non_verifies?.length ?? 0) > 0 && (
            <div className="callout warn" style={{ marginBottom: "1rem" }}><AlertTriangle size={18} /><span className="small">Produits non vérifiés (interactions non contrôlées) : <strong>{an.produits_non_verifies!.join(", ")}</strong>. Demandez conseil à un pharmacien.</span></div>
          )}
          {an.alertes.map((a, i) => (
            <div key={i} className={`alert-item ${a.niveau === "danger" ? "danger" : a.niveau === "attention" ? "warn" : "info"}`}>
              {a.niveau === "info" ? <Info size={20} /> : <AlertTriangle size={20} />}
              <div><div className="row"><strong>{a.medicaments.join(" + ")}</strong><span className={`badge ${a.niveau === "danger" ? "danger" : a.niveau === "attention" ? "warn" : "info"}`}>{LEVEL_LABEL[a.niveau]}</span><span className="badge none">{TYPE_LABEL[a.type] ?? a.type}</span></div>
                <div className="small muted" style={{ marginTop: ".3rem" }}>{a.message}</div></div>
            </div>
          ))}
        </>
      )}

      <section className="glass card" style={{ marginTop: "1.4rem" }}>
        <div className="row spread"><h3>Graphe des interactions</h3>
          <div className="tabs" role="tablist"><button role="tab" aria-selected={scope === "mine"} onClick={() => setScope("mine")}>Mes médicaments</button><button role="tab" aria-selected={scope === "all"} onClick={() => setScope("all")}>Toute la base</button></div></div>
        {gErr ? <ErrorState message={gErr} onRetry={loadGraph} /> : !g ? <Loading rows={2} /> : g.nodes.length === 0 ? <div className="empty"><ShieldCheck size={32} /><p>Rien à afficher pour l’instant.</p></div> : (
          <>
            <p className="small faint">Déplacez les cercles pour démêler le graphe. Cercle plein : votre médicament · pointillé : aucune donnée documentée.</p>
            {g.truncated && <div className="callout warn small" style={{ marginBottom: ".6rem" }}><Info size={16} /><span>Affichage limité aux {g.edges.length} interactions les plus graves sur {g.total_edges}. Utilisez la recherche pour cibler un médicament.</span></div>}
            <InteractionGraph g={g} />
            <div className="row small">{g.legend.map((l) => <span key={l.severity} className="row" style={{ gap: ".3rem" }}><i style={{ width: 22, height: 4, borderRadius: 2, background: COLOR[l.level], display: "inline-block" }} />{l.label}</span>)}</div>
            <ul className="small muted" aria-label="Liste des interactions">{g.edges.map((e) => <li key={e.id}><strong>{e.source} + {e.target}</strong> ({e.severity}) : {e.message}</li>)}</ul>
            <p className="small faint">{g.avis}</p>
          </>
        )}
      </section>
    </div>
  );
}
