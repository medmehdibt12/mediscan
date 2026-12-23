import { Database, Plus, Search } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api } from "../lib/api";
import type { BdpmHit, DrugRow, Product, ScanItem } from "../lib/types";
import { motsSimples } from "../lib/mots";
import { effectiveName, nameState } from "../lib/scanValidation";
import { StatusBadge } from "./StatusBadge";

export type Patch = Record<string, string | boolean | null>;
const MIME_NAME = "application/x-mediscan-name";
const CATS: Record<string, string> = { medicament: "Médicament", complement_alimentaire: "Complément alimentaire", parapharmacie: "Parapharmacie", autre: "Autre" };

/** Nom du médicament : le plus délicat des champs. Rien n'est choisi tout seul : on propose, vous tranchez.
 *  Les pastilles (lectures, propositions) se glissent dans le champ ; la liste vient du catalogue, la base officielle est consultée à la demande. */
export function NameField({ item, apply, busy }: { item: ScanItem; apply: (p: Patch) => Promise<boolean>; busy: boolean }) {
  const [q, setQ] = useState("");
  const [drugs, setDrugs] = useState<DrugRow[]>([]);
  const [mine, setMine] = useState<Product[]>([]);
  const [open, setOpen] = useState(false);
  const [drop, setDrop] = useState(false);
  const [bdpm, setBdpm] = useState<BdpmHit[] | null>(null);
  const [bdpmMsg, setBdpmMsg] = useState("");
  const [cat, setCat] = useState("complement_alimentaire");
  const timer = useRef<number>();
  const state = nameState(item);
  const current = effectiveName(item);

  useEffect(() => { api.get<{ products: Product[] }>("/products").then((r) => setMine(r.products)).catch(() => undefined); }, []);
  useEffect(() => {
    window.clearTimeout(timer.current);
    if (q.trim().length < 2) { setDrugs([]); return; }
    timer.current = window.setTimeout(() => {
      api.get<DrugRow[]>(`/medications/search/catalog?q=${encodeURIComponent(q.trim())}`).then(setDrugs).catch(() => setDrugs([]));
    }, 220);
    return () => window.clearTimeout(timer.current);
  }, [q]);
  useEffect(() => { setBdpm(null); setBdpmMsg(""); }, [q]);

  const myHits = q.trim().length >= 2 ? mine.filter((p) => p.name.toLowerCase().includes(q.trim().toLowerCase())) : [];
  const pick = async (name: string) => { if (await apply({ drug_name: name })) { setQ(""); setOpen(false); } };

  async function searchBdpm() {
    setBdpmMsg("");
    try { setBdpm((await api.get<{ results: BdpmHit[] }>(`/catalog/search?q=${encodeURIComponent(q.trim())}`)).results); }
    catch (e) { setBdpm([]); setBdpmMsg(e instanceof Error ? e.message : "Recherche impossible."); }
  }
  async function useCustom(name: string, composition?: string | null, category = cat) {
    if (await apply({ custom_name: name, category, composition: composition ?? null })) { setQ(""); setOpen(false); setBdpm(null); }
  }

  const candidates = item.candidates.filter((c) => c.name);
  const hints = item.hints.filter((h) => h && !candidates.some((c) => c.name.toLowerCase() === h.toLowerCase()));

  return (
    <div className="fcell" style={{ gridColumn: "1 / -1" }}>
      <div className="lab"><span>MÉDICAMENT</span><StatusBadge state={state === "missing" ? "to_choose" : state} confidence={item.fields.nom.confidence} /></div>
      <div className="row">
        <strong style={{ fontSize: "1.15rem" }}>{current ?? "— à choisir —"}</strong>
        {item.effective.perso && <span className="badge user">Produit non vérifié</span>}
      </div>
      {item.fields.nom.status === "conflict" && <div className="small muted">Les deux lectures proposent des noms différents : choisissez.</div>}
      {item.note && <div className="small muted">{motsSimples(item.note)}</div>}

      {(candidates.length > 0 || hints.length > 0) && (
        <div className="reads" aria-label="Propositions">
          {candidates.map((c) => (
            <button key={c.name} type="button" className={`chip ${current === c.name ? "on" : ""}`} draggable disabled={busy}
              onDragStart={(e) => { e.dataTransfer.setData(MIME_NAME, c.name); e.dataTransfer.setData("text/plain", c.name); e.dataTransfer.effectAllowed = "copy"; }}
              onClick={() => void pick(c.name)} title="Cliquez ou glissez vers le champ pour choisir">
              {c.name}<span className="faint small">ressemblance {Math.round(c.score > 1 ? c.score : c.score * 100)} %</span>
            </button>
          ))}
          {hints.map((h) => (
            <button key={h} type="button" className="chip" draggable onDragStart={(e) => { e.dataTransfer.setData("text/plain", h); e.dataTransfer.effectAllowed = "copy"; }}
              onClick={() => { setQ(h); setOpen(true); }} title="Piste de nom lue sur la ligne : cliquez ou glissez dans le champ pour chercher">
              <Search size={12} />{h}
            </button>
          ))}
        </div>
      )}

      <div className={`namebox ${drop ? "dropping" : ""}`}
        onDragOver={(e) => { e.preventDefault(); setDrop(true); }} onDragLeave={() => setDrop(false)}
        onDrop={(e) => {
          e.preventDefault(); setDrop(false);
          const direct = e.dataTransfer.getData(MIME_NAME); const txt = e.dataTransfer.getData("text/plain");
          if (direct) void pick(direct); else if (txt) { setQ(txt.slice(0, 80)); setOpen(true); }
        }}>
        <input className="input" placeholder="Chercher un médicament, ou glissez une proposition ici" value={q} disabled={busy}
          onChange={(e) => { setQ(e.target.value); setOpen(true); }} onFocus={() => setOpen(true)} onBlur={() => window.setTimeout(() => setOpen(false), 160)}
          aria-label="Rechercher le nom du médicament" maxLength={80} />
        {open && (drugs.length > 0 || myHits.length > 0) && (
          <div className="suggest" role="listbox">
            {myHits.map((p) => (
              <button key={`p${p.id}`} type="button" onMouseDown={(e) => e.preventDefault()} onClick={() => void pick(p.name)}>
                <strong>{p.name}</strong> <span className="badge user">Mon produit</span>
              </button>
            ))}
            {drugs.map((d) => (
              <button key={d.id} type="button" onMouseDown={(e) => e.preventDefault()} onClick={() => void pick(d.brand_name)}>
                <strong>{d.brand_name}</strong> <span className="muted small">{d.dci}{d.strength ? ` · ${d.strength}` : ""}</span>
              </button>
            ))}
          </div>
        )}
      </div>

      {q.trim().length >= 2 && (
        <div className="callout" style={{ flexDirection: "column", gap: ".6rem" }}>
          <div className="row">
            <button type="button" className="btn sm" onClick={() => void searchBdpm()}><Database size={15} /> Chercher dans la liste officielle française</button>
            <span className="small muted">Simple recherche : rien n’est ajouté sans votre accord.</span>
          </div>
          {bdpmMsg && <div className="small muted">{bdpmMsg}</div>}
          {bdpm && bdpm.length === 0 && !bdpmMsg && <div className="small muted">Aucun résultat dans la liste officielle.</div>}
          {bdpm?.map((h) => (
            <div key={`${h.brand_name}${h.strength}`} className="row spread small">
              <span><strong>{h.brand_name}</strong> <span className="muted">{h.dci}{h.strength ? ` · ${h.strength}` : ""}</span></span>
              {h.deja_au_catalogue
                ? <button type="button" className="btn sm" onClick={() => void pick(h.deja_au_catalogue!)}>Choisir</button>
                : <button type="button" className="btn sm" onClick={() => void useCustom(h.brand_name, h.dci, "medicament")}><Plus size={14} /> Utiliser ce médicament</button>}
            </div>
          ))}
          <div className="row small">
            <span className="muted">Vous ne le trouvez pas ?</span>
            <select className="input" style={{ width: "auto" }} value={cat} onChange={(e) => setCat(e.target.value)} aria-label="Catégorie du produit">
              {Object.entries(CATS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
            <button type="button" className="btn sm" onClick={() => void useCustom(q.trim())} disabled={busy}><Plus size={14} /> Utiliser « {q.trim()} » (non vérifié)</button>
          </div>
          <div className="small faint">Un produit non vérifié est conservé chez vous uniquement : ses doses maximales ne sont pas contrôlées. Ses interactions le sont seulement si sa composition est connue.</div>
        </div>
      )}
    </div>
  );
}
