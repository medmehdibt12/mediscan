import { AlertTriangle, Info, Plus, Search, ShieldAlert, X } from "lucide-react";
import { useEffect, useState } from "react";
import { ErrorState } from "../components/States";
import { api } from "../lib/api";
import {
  ALLERGY_BADGE, ALLERGY_LABEL, FACT_KINDS, FACT_LABEL, INTENT_LABEL, INTERACTION_BADGE, INTERACTION_LABEL, STATUS_LABEL, addPick, orMissing, pickKey, toItems,
  type AskResult, type Analysis, type Card, type Pick, type SearchResult,
} from "../lib/knowledge";

function Source({ p }: { p: { source?: { name: string; url?: string | null } | null; country?: string | null; fetched_at?: string | null; validation_status?: string | null } }) {
  if (!p.source) return null;
  return (
    <span className="small faint">
      Source : {p.source.url ? <a href={p.source.url} target="_blank" rel="noreferrer noopener">{p.source.name}</a> : p.source.name}
      {p.country ? ` · ${p.country}` : ""}{p.fetched_at ? ` · consulté le ${p.fetched_at.slice(0, 10)}` : ""}{p.validation_status ? ` · ${STATUS_LABEL[p.validation_status] ?? p.validation_status}` : ""}
    </span>
  );
}

function Picker({ picks, setPicks }: { picks: Pick[]; setPicks: (p: Pick[]) => void }) {
  const [q, setQ] = useState("");
  const [res, setRes] = useState<SearchResult | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    if (q.trim().length < 2) { setRes(null); return; }
    const t = setTimeout(() => { api.get<SearchResult>(`/knowledge/search?q=${encodeURIComponent(q.trim())}&limit=8`).then((r) => { setRes(r); setErr(""); }).catch((e: Error) => setErr(e.message)); }, 250);
    return () => clearTimeout(t);
  }, [q]);
  return (
    <div>
      <div className="row" style={{ position: "relative" }}>
        <Search size={18} aria-hidden style={{ position: "absolute", left: 12 }} />
        <input className="input" style={{ paddingLeft: "2.3rem" }} value={q} onChange={(e) => setQ(e.target.value)} placeholder="Chercher un médicament ou une substance (ex. Doliprane, ibuprofène)" aria-label="Rechercher un médicament" />
      </div>
      {err && <p className="field-err">{err}</p>}
      {res && (
        <div className="glass card" style={{ marginTop: ".5rem", maxHeight: 260, overflow: "auto" }} role="listbox" aria-label="Résultats">
          {!res.found && <p className="small muted">{res.message ?? "Non trouvé dans la base locale."}</p>}
          {res.products.map((p) => (
            <button key={`p${p.id}`} type="button" className="chip" style={{ margin: ".15rem" }} onClick={() => { setPicks(addPick(picks, { key: pickKey("p", p.id), label: p.name, sub: p.country ?? "", product_id: p.id })); }}>
              <Plus size={14} /> {p.name}{p.strength ? ` ${p.strength}` : ""} <span className="faint">{p.country}</span>
            </button>
          ))}
          {res.substances.map((s) => (
            <button key={`s${s.id}`} type="button" className="chip" style={{ margin: ".15rem" }} onClick={() => { setPicks(addPick(picks, { key: pickKey("s", s.id), label: s.name, sub: "substance", name: s.name })); }}>
              <Plus size={14} /> {s.name} <span className="faint">substance</span>
            </button>
          ))}
        </div>
      )}
      <div className="row" style={{ marginTop: ".7rem" }} aria-label="Sélection">
        {picks.length === 0 && <span className="small muted">Aucun médicament sélectionné. Choisissez-en jusqu’à 12.</span>}
        {picks.map((p) => (
          <span key={p.key} className="chip">{p.label}{p.sub && p.sub !== "substance" ? <span className="faint"> {p.sub}</span> : null}
            <button type="button" aria-label={`Retirer ${p.label}`} onClick={() => setPicks(picks.filter((x) => x.key !== p.key))} style={{ border: 0, background: "none", cursor: "pointer", color: "inherit", display: "inline-grid" }}><X size={14} /></button></span>
        ))}
      </div>
    </div>
  );
}

function CompareTable({ items }: { items: Card[] }) {
  const rows: [string, (c: Card) => string][] = [
    ["Pays de la fiche", (c) => orMissing(c.country)],
    ["Composition active", (c) => orMissing(c.components.filter((x) => x.role === "active").map((x) => `${x.name}${x.amount ? ` ${x.amount}` : ""}`).join(", "))],
    ["Forme", (c) => orMissing(c.form)], ["Dosage", (c) => orMissing(c.strength)], ["Voie", (c) => orMissing(c.route)],
    ["Fabricant", (c) => orMissing(c.manufacturer)],
    ["Générique", (c) => (c.is_generic === undefined || c.entity === "substance" ? "information non disponible" : c.is_generic ? "oui" : "non / non précisé")],
    ["Délivrance", (c) => orMissing(c.rx_status)],
    ["Classes", (c) => orMissing(c.classes.map((x) => x.name).join(", "))],
  ];
  return (
    <div className="tablewrap"><table className="cmp">
      <caption className="small muted" style={{ textAlign: "left" }}>Informations côte à côte, sans classement : aucun médicament n’est présenté comme « meilleur ».</caption>
      <thead><tr><th scope="col">Rubrique</th>{items.map((c) => <th scope="col" key={`${c.entity}${c.id}`}>{c.name}</th>)}</tr></thead>
      <tbody>
        {rows.map(([label, f]) => (<tr key={label}><th scope="row">{label}</th>{items.map((c) => { const v = f(c); return <td key={`${c.entity}${c.id}`} className={v === "information non disponible" ? "faint" : ""}>{v}</td>; })}</tr>))}
        <tr><th scope="row">Allergies déclarées</th>{items.map((c) => <td key={`${c.entity}${c.id}`}><span className={`badge ${ALLERGY_BADGE[c.allergy_check.level]}`}>{ALLERGY_LABEL[c.allergy_check.level]}</span></td>)}</tr>
      </tbody>
    </table></div>
  );
}

function Result({ an }: { an: Analysis }) {
  const s = an.allergy_summary;
  const inter = an.interactions;
  return (
    <div style={{ marginTop: "1.2rem" }}>
      {an.unresolved.map((u, i) => (
        <div key={i} className="callout warn" style={{ marginBottom: ".6rem" }}><AlertTriangle size={18} /><div><strong>« {u.input} »</strong> — {u.reason}
          {u.candidates && <div className="small">Candidats : {u.candidates.map((c) => `${c.name}${c.country ? ` (${c.country})` : ""}`).join(", ")}</div>}</div></div>
      ))}
      {an.items.length > 0 && (
        <>
          <div className="glass card">
            <h3>Allergies déclarées</h3>
            <div className="row">
              {(["confirmed", "to_verify", "insufficient", "none_found"] as const).map((k) => <span key={k} className={`badge ${ALLERGY_BADGE[k]}`}>{ALLERGY_LABEL[k]} : {s[k]}</span>)}
            </div>
            {an.items.map((c) => c.allergy_check.findings.map((f, i) => (
              <div key={`${c.id}-${i}`} className="small" style={{ marginTop: ".5rem" }}><span className={`badge ${ALLERGY_BADGE[f.level]}`}>{ALLERGY_LABEL[f.level]}</span> <strong>{c.name}</strong> — {f.explanation}</div>
            )))}
            {an.items.some((c) => c.allergy_check.notice) && <p className="small muted" style={{ marginTop: ".6rem" }}>{an.items.find((c) => c.allergy_check.notice)!.allergy_check.notice}</p>}
            <p className="small muted">« Aucun lien trouvé » ne signifie jamais « sans risque » : MediScan ne connaît que les compositions de sa base.</p>
          </div>
          <div className="glass card"><h3>Comparaison</h3><CompareTable items={an.items} /></div>
          <div className="glass card">
            <h3>Interactions entre les médicaments sélectionnés</h3>
            {an.items.length < 2 && <p className="small muted">Sélectionnez au moins deux éléments pour comparer.</p>}
            {inter.interactions.map((x, i) => (
              <div key={i} className={`alert-item ${INTERACTION_BADGE[x.level] === "danger" ? "danger" : INTERACTION_BADGE[x.level] === "warn" ? "warn" : "info"}`}>
                {x.level === "minor" ? <Info size={20} /> : <ShieldAlert size={20} />}
                <div>
                  <div className="row"><strong>{x.substances.join(" + ")}</strong><span className={`badge ${INTERACTION_BADGE[x.level]}`}>{INTERACTION_LABEL[x.level]}</span>{x.source_level && <span className="badge none">niveau de la source : {x.source_level}</span>}</div>
                  {x.description && <div className="small" style={{ marginTop: ".3rem" }}>{x.description}</div>}
                  {x.mechanism && <div className="small muted">Mécanisme : {x.mechanism}</div>}
                  {x.consequences && <div className="small muted">Conséquences : {x.consequences}</div>}
                  {x.precautions && <div className="small muted">Précautions : {x.precautions}</div>}
                  <div className="small faint">Pourquoi : {x.why}</div>
                  <Source p={x} />
                </div>
              </div>
            ))}
            {inter.duplicates.map((d, i) => <div key={i} className="callout warn" style={{ marginTop: ".5rem" }}><AlertTriangle size={18} /><span className="small">{d.message}</span></div>)}
            {inter.pairs.filter((p) => p.status !== "documented" && p.status !== "same_substance").map((p, i) => (
              <p key={i} className="small muted"><span className={`badge ${p.status === "insufficient_data" ? "none" : "info"}`}>{p.status === "insufficient_data" ? "Données insuffisantes" : "Aucune interaction documentée"}</span> {p.entities.join(" / ")} — {p.note}</p>
            ))}
            <p className="small muted" style={{ marginTop: ".6rem" }}>{inter.notice}</p>
          </div>
          {an.items.map((c) => (
            <div key={`${c.entity}${c.id}`} className="glass card">
              <div className="row spread"><h3>{c.name}</h3><Source p={c} /></div>
              {FACT_KINDS.map((k) => {
                const list = c.facts[k] ?? [];
                return (
                  <div key={k} style={{ marginTop: ".6rem" }}>
                    <strong className="small">{FACT_LABEL[k]}</strong>
                    {list.length === 0 && <p className="small faint">information non disponible — aucune source importée pour cette rubrique.</p>}
                    {list.map((f, i) => <div key={i} className="small" style={{ marginTop: ".25rem" }}>{f.text}<br /><Source p={f} />{f.language && f.language !== "fr" ? <span className="small faint"> · texte original ({f.language})</span> : null}</div>)}
                  </div>
                );
              })}
            </div>
          ))}
        </>
      )}
      {an.pregnancy_context && <div className="callout warn" style={{ marginTop: "1rem" }}><AlertTriangle size={18} /><span className="small">{an.pregnancy_context.message}</span></div>}
      <div className="callout" style={{ marginTop: "1rem" }}><Info size={18} /><div className="small">{an.disclaimer}<br /><strong>{an.emergency}</strong></div></div>
    </div>
  );
}

function Ask() {
  const [q, setQ] = useState("");
  const [r, setR] = useState<AskResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const send = async (e: React.FormEvent) => {
    e.preventDefault();
    if (q.trim().length < 2) return;
    setBusy(true); setErr("");
    try { setR(await api.post<AskResult>("/knowledge/ask", { question: q.trim() })); } catch (x) { setErr((x as Error).message); } finally { setBusy(false); }
  };
  return (
    <section className="glass card" style={{ marginTop: "1.4rem" }}>
      <h3>Poser une question</h3>
      <p className="small muted">Réponses extraites de la base avec leurs sources : aucun texte n’est généré ni inventé. Exemples : « Chnowa edwa eli fih paracetamol ? », « Coumadine et Advil ensemble ? ».</p>
      <form className="row" onSubmit={send}>
        <input className="input grow" value={q} onChange={(e) => setQ(e.target.value)} maxLength={400} placeholder="Votre question" aria-label="Votre question" />
        <button className="btn primary" disabled={busy || q.trim().length < 2}>{busy ? "Recherche…" : "Demander"}</button>
      </form>
      {err && <ErrorState message={err} />}
      {r && (
        <div style={{ marginTop: ".9rem" }} aria-live="polite">
          <div className="row"><span className="badge info">{INTENT_LABEL[r.intent] ?? r.intent}</span><span className="badge none">confiance du modèle : {Math.round(r.confidence * 100)} % (non calibrée)</span><span className="badge none">{r.mode === "extractive" ? "réponse extractive, sans LLM" : r.mode}</span></div>
          <div className={`callout ${r.safety ? "warn" : ""}`} style={{ marginTop: ".6rem" }}>{r.safety ? <ShieldAlert size={18} /> : <Info size={18} />}<span dir="auto">{r.answer}</span></div>
          {r.entities.length > 0 && <p className="small muted">Médicaments reconnus : {r.entities.map((e) => `${e.name} (« ${e.matched_text} »)`).join(", ")}</p>}
          {r.sections.map((s, i) => (
            <div key={i} style={{ marginTop: ".7rem" }}><strong className="small">{s.title}</strong>
              {s.items.map((it, j) => <div key={j} className="small" style={{ marginTop: ".2rem" }}>{it.level && <span className={`badge ${ALLERGY_BADGE[it.level as keyof typeof ALLERGY_BADGE] ?? "none"}`}>{ALLERGY_LABEL[it.level as keyof typeof ALLERGY_LABEL] ?? it.level}</span>} {it.text}{it.why ? <div className="faint">Pourquoi : {it.why}</div> : null}{it.source ? <div className="faint">Source : {it.source}{it.country ? ` · ${it.country}` : ""}</div> : null}</div>)}
            </div>
          ))}
          {r.sources.length > 0 && <div style={{ marginTop: ".8rem" }}><strong className="small">Sources</strong>{r.sources.map((s, i) => <div key={i}><Source p={{ source: s.source ? { name: s.source, url: s.url } : null, country: s.country, fetched_at: s.fetched_at, validation_status: s.validation_status }} /></div>)}</div>}
          <p className="small faint" style={{ marginTop: ".6rem" }}>{r.disclaimer}</p>
        </div>
      )}
    </section>
  );
}

export default function Analyse() {
  const [picks, setPicks] = useState<Pick[]>([]);
  const [mine, setMine] = useState(false);
  const [an, setAn] = useState<Analysis | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const run = async () => {
    setBusy(true); setErr("");
    try { setAn(await api.post<Analysis>("/analysis/compare", { items: toItems(picks), include_my_medications: mine })); } catch (x) { setErr((x as Error).message); setAn(null); } finally { setBusy(false); }
  };
  return (
    <div>
      <div className="page-head"><h2>Comparer des médicaments</h2><p>Sélectionnez plusieurs médicaments : composition, allergies déclarées et interactions documentées, côte à côte. Chaque information indique sa source, son pays et sa date ; ce qui manque est signalé.</p></div>
      <section className="glass card">
        <Picker picks={picks} setPicks={setPicks} />
        <label className="row small" style={{ marginTop: ".8rem" }}><input type="checkbox" checked={mine} onChange={(e) => setMine(e.target.checked)} /> Inclure mes médicaments actifs</label>
        <div className="row" style={{ marginTop: ".8rem" }}>
          <button className="btn primary" type="button" disabled={busy || (picks.length === 0 && !mine)} onClick={run}>{busy ? "Analyse…" : "Analyser"}</button>
          {picks.length > 0 && <button className="btn ghost" type="button" onClick={() => { setPicks([]); setAn(null); }}>Tout effacer</button>}
        </div>
      </section>
      {err && <ErrorState message={err} onRetry={run} />}
      {an && <Result an={an} />}
      <Ask />
    </div>
  );
}
