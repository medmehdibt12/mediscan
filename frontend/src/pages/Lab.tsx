import { AlertTriangle, FlaskConical, Info } from "lucide-react";
import { useEffect, useState } from "react";
import { ErrorState, Loading } from "../components/States";
import { api } from "../lib/api";

/* eslint-disable @typescript-eslint/no-explicit-any */
type R = any;
const pct = (x: number | undefined | null) => (x === undefined || x === null ? "—" : `${(x * 100).toFixed(1)} %`);
const FR_INTENT: Record<string, string> = { drug_info: "fiche médicament", allergy: "allergie", interaction: "interaction", adverse_effect: "effets indésirables", biomedical_info: "info biomédicale", scientific_explanation: "explication scientifique", scan_help: "aide au scan", medical_advice_request: "conseil médical", out_of_scope: "hors sujet" };

function Confusion({ m }: { m: { labels: string[]; matrix: number[][] } }) {
  return (
    <div className="tablewrap"><table className="mat" aria-label="Matrice de confusion : lignes = classe réelle, colonnes = classe prédite">
      <thead><tr><th>réel ↓ / prédit →</th>{m.labels.map((l) => <th key={l} title={l}>{(FR_INTENT[l] ?? l).slice(0, 9)}</th>)}</tr></thead>
      <tbody>{m.matrix.map((row, i) => <tr key={i}><th scope="row">{FR_INTENT[m.labels[i]] ?? m.labels[i]}</th>{row.map((v, j) => <td key={j} className={i === j && v > 0 ? "hi" : v > 0 ? "" : "faint"} style={v > 0 && i !== j ? { background: "var(--bad-bg)" } : undefined}>{v}</td>)}</tr>)}</tbody>
    </table></div>
  );
}

function Curve({ pts }: { pts: { train_fraction: number; test_macro_f1: number; manual_macro_f1: number; templates: number }[] }) {
  const W = 420, H = 190, L = 40, B = 28;
  const x = (i: number) => L + (i / (pts.length - 1)) * (W - L - 10);
  const y = (v: number) => H - B - v * (H - B - 10);
  const path = (k: "test_macro_f1" | "manual_macro_f1") => pts.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)} ${y(p[k]).toFixed(1)}`).join(" ");
  return (
    <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Courbe d’apprentissage : F1 macro selon la part de gabarits d’entraînement" style={{ width: "100%", maxWidth: 520 }}>
      {[0, 0.25, 0.5, 0.75, 1].map((v) => <g key={v}><line x1={L} x2={W - 10} y1={y(v)} y2={y(v)} stroke="var(--border)" /><text x={L - 6} y={y(v) + 4} textAnchor="end" fontSize="10" fill="var(--muted)">{v}</text></g>)}
      {pts.map((p, i) => <text key={i} x={x(i)} y={H - 10} textAnchor={i === pts.length - 1 ? "end" : "middle"} fontSize="10" fill="var(--muted)">{Math.round(p.train_fraction * 100)} %</text>)}
      <path d={path("test_macro_f1")} fill="none" stroke="var(--primary)" strokeWidth="2.5" />
      <path d={path("manual_macro_f1")} fill="none" stroke="var(--warn)" strokeWidth="2.5" strokeDasharray="5 3" />
      <text x={L + 4} y={14} fontSize="11" fill="var(--primary)">— gabarits tenus à l’écart</text><text x={L + 170} y={14} fontSize="11" fill="var(--warn)">- - jeu manuel (144 phrases)</text>
    </svg>
  );
}

function Report({ id }: { id: string }) {
  const [r, setR] = useState<R>(null);
  const [err, setErr] = useState("");
  useEffect(() => { setR(null); api.get<R>(`/lab/runs/${id}`).then(setR).catch((e: Error) => setErr(e.message)); }, [id]);
  if (err) return <ErrorState message={err} />;
  if (!r) return <Loading rows={3} />;
  const it = r.intent, rs = r.resolver, ex = r.extractor;
  const algos = [...it.algorithms_compared].sort((a: R, b: R) => b.cv_macro_f1_mean - a.cv_macro_f1_mean);
  const ev = it.evaluation;
  return (
    <div>
      <section className="glass card">
        <h3>Jeux de données</h3>
        <div className="callout warn"><AlertTriangle size={18} /><span className="small">{it.dataset.description}</span></div>
        <p className="small">{it.dataset.rows} phrases · {it.dataset.templates} gabarits · empreinte {it.dataset.sha256_16} · test manuel : {it.dataset.manual_test.rows} phrases écrites à la main, jamais utilisées pour entraîner ni choisir un modèle.</p>
        <div className="row small">{Object.entries(it.dataset.by_intent as Record<string, number>).map(([k, v]) => <span key={k} className="badge none">{FR_INTENT[k] ?? k} : {v}</span>)}</div>
        <div className="row small" style={{ marginTop: ".4rem" }}>{Object.entries(it.dataset.by_language as Record<string, number>).map(([k, v]) => <span key={k} className="badge info">{k === "tn" ? "arabizi tunisien" : k} : {v}</span>)}</div>
        <p className="small muted" style={{ marginTop: ".5rem" }}>Découpage : {it.split.method}. Apprentissage {it.split.train_rows} lignes ({it.split.train_templates} gabarits) · test {it.split.test_rows} lignes ({it.split.test_templates} gabarits) · {it.split.cv}.</p>
      </section>

      <section className="glass card">
        <h3>1. Reconnaissance d’un nom de médicament (fautes, accents, OCR)</h3>
        <p className="small muted">{rs.entities_total} entités réelles (catalogue + répertoire ANMPS), {rs.val_entities} en validation / {rs.test_entities} en test. {rs.noise_note} Seuil choisi sur la validation avec ≤ 3 % de faux positifs sur des mots qui ne sont pas des médicaments.</p>
        <div className="tablewrap"><table className="cmp"><thead><tr><th>Algorithme</th><th>Seuil</th><th>Exactitude top-1 (test)</th><th>Faux positifs (non-médicaments)</th><th>ms / requête</th></tr></thead>
          <tbody>{Object.entries(rs.algorithms as Record<string, R>).map(([k, v]) => <tr key={k} style={k === rs.selected ? { fontWeight: 700 } : undefined}><th scope="row">{k}{k === rs.selected ? " ✓ retenu" : ""}</th><td>{v.threshold}</td><td>{pct(v.test.acc_at_1)}</td><td>{pct(v.false_positive_rate_test)}{v.false_positives_test.length ? <span className="faint"> ({v.false_positives_test.slice(0, 3).join(", ")})</span> : null}</td><td>{v.ms_per_query}</td></tr>)}</tbody></table></div>
        <p className="small" style={{ marginTop: ".6rem" }}>Extraction dans des phrases libres (jeu manuel) : précision <strong>{pct(ex.precision)}</strong> · rappel <strong>{pct(ex.recall)}</strong> · F1 <strong>{pct(ex.f1)}</strong> ({ex.tp} corrects, {ex.fp} en trop, {ex.fn} manqués). {ex.note}</p>
        {ex.errors.length > 0 && <details><summary className="small">Erreurs de l’extraction ({ex.errors.length})</summary>{ex.errors.map((e: R, i: number) => <div key={i} className="small muted">« {e.text} » — attendu : {e.expected.join(", ") || "—"} ; trouvé : {e.found.join(", ") || "—"}</div>)}</details>}
      </section>

      <section className="glass card">
        <h3>2. Compréhension de la question (intention)</h3>
        <p className="small muted">{it.algorithms_compared.length} configurations comparées par validation croisée en groupes (F1 macro). Retenu : <strong>{it.selected.family}</strong> {JSON.stringify(it.selected.params)}.</p>
        <div className="tablewrap"><table className="cmp"><thead><tr><th>Famille</th><th>Hyperparamètres</th><th>F1 macro (CV, moyenne ± écart)</th><th>s</th></tr></thead>
          <tbody>{algos.map((a: R, i: number) => <tr key={i}><th scope="row">{a.family}</th><td>{JSON.stringify(a.params)}</td><td>{a.cv_macro_f1_mean.toFixed(3)} ± {a.cv_macro_f1_std.toFixed(3)}</td><td>{a.seconds}</td></tr>)}</tbody></table></div>
        <div className="grid2" style={{ marginTop: "1rem" }}>
          <div><strong className="small">Gabarits tenus à l’écart</strong><p className="small">exactitude {pct(ev.held_out_templates.accuracy)} · F1 macro {pct(ev.held_out_templates.macro_f1)}</p></div>
          <div><strong className="small">Jeu manuel (144 phrases)</strong><p className="small">exactitude {pct(ev.manual_test.accuracy)} · F1 macro {pct(ev.manual_test.macro_f1)}</p></div>
        </div>
        <h4 style={{ marginTop: "1rem" }}>Matrice de confusion — jeu manuel</h4><Confusion m={ev.manual_test.confusion_matrix} />
        <h4 style={{ marginTop: "1rem" }}>Matrice de confusion — gabarits tenus à l’écart</h4><Confusion m={ev.held_out_templates.confusion_matrix} />
        <h4 style={{ marginTop: "1rem" }}>Précision, rappel et F1 par classe (jeu manuel)</h4>
        <div className="tablewrap"><table className="cmp"><thead><tr><th>Classe</th><th>Précision</th><th>Rappel</th><th>F1</th><th>n</th></tr></thead>
          <tbody>{Object.entries(ev.manual_test.per_class as Record<string, R>).map(([k, v]) => <tr key={k}><th scope="row">{FR_INTENT[k] ?? k}</th><td>{v.precision}</td><td>{v.recall}</td><td>{v.f1}</td><td>{v.support}</td></tr>)}</tbody></table></div>
        <h4 style={{ marginTop: "1rem" }}>Courbe d’apprentissage</h4><Curve pts={it.learning_curve} />
        <p className="small muted">La courbe monte encore quand on ajoute des gabarits : davantage de formulations variées aiderait probablement (hypothèse, non testée).</p>
        {it.manual_errors.length > 0 && <details><summary className="small">Phrases mal classées ({it.manual_errors.length})</summary>{it.manual_errors.map((e: R, i: number) => <div key={i} className="small muted">« {e.text} » — attendu : {FR_INTENT[e.expected] ?? e.expected} ; prédit : {FR_INTENT[e.predicted] ?? e.predicted}</div>)}</details>}
      </section>

      <section className="glass card">
        <h3>Limites</h3>
        <ul className="small">{it.limits.map((l: string, i: number) => <li key={i}>{l}</li>)}</ul>
        <p className="small muted">Garde-fous par règles (hors métriques du modèle) : les demandes de dose, d’arrêt, de diagnostic, de prescription ou d’urgence sont toujours refusées/orientées, quel que soit le score du modèle.</p>
        <h4>Non mesuré dans cette exécution</h4>
        {r.not_measured.map((n: R, i: number) => <p key={i} className="small"><span className="badge none">{n.status}</span> <strong>{n.name}</strong> — {n.detail}</p>)}
        <p className="small faint">Environnement : Python {r.environment.python}, scikit-learn {r.environment.sklearn}, graine {r.environment.seed} · durée {r.duration_seconds} s.</p>
      </section>
    </div>
  );
}

export default function Lab() {
  const [o, setO] = useState<R>(null);
  const [runs, setRuns] = useState<R[]>([]);
  const [sel, setSel] = useState("");
  const [err, setErr] = useState("");
  useEffect(() => {
    Promise.all([api.get<R>("/lab/overview"), api.get<R[]>("/lab/runs")]).then(([ov, rs]) => { setO(ov); setRuns(rs); if (rs[0]) setSel(rs[0].run_id); }).catch((e: Error) => setErr(e.message));
  }, []);
  if (err) return <ErrorState message={err} />;
  if (!o) return <Loading rows={3} />;
  const k = o.knowledge;
  return (
    <div>
      <div className="page-head"><h2><FlaskConical size={22} aria-hidden /> Laboratoire IA</h2><p>Tout ce qui s’affiche ici provient d’exécutions réelles de l’entraînement et de comptages de la base. Rien n’est saisi à la main ; ce qui n’a pas été mesuré est indiqué « non mesuré ».</p></div>
      <section className="glass card">
        <h3>Base de connaissances (en direct)</h3>
        <div className="row small">{Object.entries(k.products_by_country as Record<string, number>).map(([c, n]) => <span key={c} className="badge info">produits {c === "null" ? "(pays non renseigné — catalogue MediScan)" : c} : {n}</span>)}
          <span className="badge none">substances : {k.substances}</span><span className="badge none">interactions sourcées : {k.interaction_records}</span></div>
        <div className="row small" style={{ marginTop: ".4rem" }}>{["indication", "contraindication", "side_effect", "precaution"].map((f) => <span key={f} className={`badge ${k.facts_by_kind[f] ? "ok" : "none"}`}>{f === "indication" ? "indications" : f === "contraindication" ? "contre-indications" : f === "side_effect" ? "effets indésirables" : "précautions"} : {k.facts_by_kind[f] ?? 0}</span>)}</div>
        <p className="small muted">{k.note}</p>
        <p className="small">Modèles actifs : intention <strong>{o.ml.intent_model ?? "aucun (repli par règles)"}</strong> · résolution de noms <strong>{o.ml.resolver ?? "—"}</strong> · moteur : {o.ml.engine === "model" ? "modèle appris" : "règles"}.</p>
      </section>
      <div className="callout" style={{ margin: "1rem 0" }}><Info size={18} /><ul className="small" style={{ margin: 0, paddingLeft: "1rem" }}>{o.honesty.map((h: string, i: number) => <li key={i}>{h}</li>)}</ul></div>
      {runs.length === 0 ? <div className="state-box"><p><strong>Aucune exécution enregistrée.</strong></p><p className="small muted">Lancez <code>python -m medml.train_all</code> dans le dossier backend.</p></div> : (
        <>
          <section className="glass card">
            <h3>Historique des exécutions</h3>
            <div className="tablewrap"><table className="cmp"><thead><tr><th>Exécution</th><th>Noms : algorithme (exactitude)</th><th>Extraction F1</th><th>Intention F1 (écart / manuel)</th><th /></tr></thead>
              <tbody>{runs.map((x) => <tr key={x.run_id}><th scope="row">{x.run_id}</th><td>{x.resolver.algo} ({pct(x.resolver.acc_at_1_test)})</td><td>{pct(x.extractor_f1)}</td><td>{pct(x.intent.held_out_macro_f1)} / {pct(x.intent.manual_macro_f1)}</td><td><button className="btn sm" onClick={() => setSel(x.run_id)} aria-pressed={sel === x.run_id}>{sel === x.run_id ? "Affichée" : "Voir"}</button></td></tr>)}</tbody></table></div>
          </section>
          {sel && <Report id={sel} />}
        </>
      )}
    </div>
  );
}
